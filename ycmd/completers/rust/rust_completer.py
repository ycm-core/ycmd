# Copyright (C) 2015-2020 ycmd contributors
#
# This file is part of ycmd.
#
# ycmd is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# ycmd is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with ycmd.  If not, see <http://www.gnu.org/licenses/>.

import logging
import os
import subprocess
from subprocess import PIPE
from pathlib import Path

from ycmd import responses, utils
from ycmd.completers.language_server import language_server_completer
from ycmd.completers.language_server import language_server_protocol as lsp
from ycmd.utils import LOGGER, re


LOGFILE_FORMAT = 'ra_'
RUST_ROOT = os.path.abspath(
  os.path.join( os.path.dirname( __file__ ), '..', '..', '..', 'third_party',
                'rust-analyzer' ) )
RA_BIN_DIR = os.path.join( RUST_ROOT, 'bin' )
RUSTC_EXECUTABLE = utils.FindExecutable( os.path.join( RA_BIN_DIR, 'rustc' ) )
RA_EXECUTABLE = utils.FindExecutable( os.path.join(
    RA_BIN_DIR, 'rust-analyzer' ) )
RA_VERSION_REGEX = re.compile( r'^rust-analyzer (?P<version>.*)$' )
# cargo locate-project only reads manifests, so this is generous
CARGO_LOCATE_PROJECT_TIMEOUT = 5


def _GetCommandOutput( command ):
  return utils.ToUnicode(
    utils.SafePopen( command,
                     stdin_windows = PIPE,
                     stdout = PIPE,
                     stderr = PIPE ).communicate()[ 0 ].rstrip() )


def _GetRAVersion( ra_path ):
  ra_version = _GetCommandOutput( [ ra_path, '--version' ] )
  match = RA_VERSION_REGEX.match( ra_version )
  if not match:
    LOGGER.error( 'Cannot parse Rust Language Server version: %s', ra_version )
    return None
  return match.group( 'version' )


def ShouldEnableRustCompleter( user_options ):
  if ( 'rls_binary_path' in user_options and
       not user_options[ 'rust_toolchain_root' ] ):
    LOGGER.warning( 'rls_binary_path detected. '
                    'Did you mean rust_toolchain_root?' )

  if user_options[ 'rust_toolchain_root' ]:
    # Listen to what the user wanted to use
    ra = os.path.join( user_options[ 'rust_toolchain_root' ],
                       'bin', 'rust-analyzer' )
    if not utils.FindExecutable( ra ):
      LOGGER.error( 'Not using Rust completer: no rust-analyzer '
                    'executable found at %s', ra )
      return False
    else:
      return True
  else:
    return bool( RA_EXECUTABLE )


class RustCompleter( language_server_completer.LanguageServerCompleter ):
  def __init__( self, user_options ):
    super().__init__( user_options )
    if user_options[ 'rust_toolchain_root' ]:
      self._rust_root = user_options[ 'rust_toolchain_root' ]
    else:
      self._rust_root = os.path.dirname( os.path.dirname( RA_EXECUTABLE ) )
    self._ra_path = utils.FindExecutable(
        os.path.join( self._rust_root, 'bin', 'rust-analyzer' ) )
    self._cargo_path = ( utils.FindExecutable(
                           os.path.join( self._rust_root, 'bin', 'cargo' ) ) or
                         utils.FindExecutable( 'cargo' ) )


  def _Reset( self ):
    self._server_progress = 'starting'
    self._server_ready = False
    # Directory -> cargo workspace root (or None), until the server restarts
    self._cargo_workspace_roots = {}
    super()._Reset()


  def GetServerName( self ):
    return 'Rust Language Server'


  def GetCommandLine( self ):
    return [ self._ra_path ]


  def GetServerEnvironment( self ):
    env = os.environ.copy()
    old_path = env[ 'PATH' ]
    ra_bin_dir = os.path.join( self._rust_root, 'bin' )
    env[ 'PATH' ] = ra_bin_dir + os.pathsep + old_path
    if LOGGER.isEnabledFor( logging.DEBUG ):
      env[ 'RA_LOG' ] = 'rust_analyzer=trace'
    return env


  def GetWorkspaceForFilepath( self, filepath, strict = False ):
    # For every unique workspace, rust analyzer launches a nuclear
    # weapon^h^h^h^h new server and indexes the internet. Try to minimise the
    # number of such launches.

    # If filepath is a subdirectory of the manually-specified project root, use
    # the project root
    if 'project_directory' in self._settings:
      project_root = utils.AbsolutePath( self._settings[ 'project_directory' ],
                                         self._extra_conf_dir )

      prp = Path( project_root )
      for parent in Path( filepath ).absolute().parents:
        if parent == prp:
          return project_root

    # Otherwise, we might not have one configured, or it's a totally different
    # project. Ask cargo, which knows about [workspace] members, excludes, etc.
    if candidate := self._CargoWorkspaceRoot( os.path.dirname( filepath ) ):
      return candidate

    # If cargo can't tell us (e.g. it's not installed, or the manifest is
    # invalid), our main heuristic is:
    #  - find the nearest Cargo.lock, and assume that's the root
    #  - otherwise find the _furthest_ Cargo.toml and assume that's the root
    #  - otherwise use the project root directory that we previously calculated.
    #
    # We never use the directory of the file as that could just be anything
    # random, and we might as well just use the original project in that case
    if candidate := self.FindProjectFromRootFiles( filepath,
                                                   [ 'Cargo.lock' ],
                                                   nearest = True ):
      return candidate

    if candidate := self.FindProjectFromRootFiles( filepath,
                                                   [ 'Cargo.toml' ],
                                                   nearest = False ):
      return candidate

    # Never use the directory of the file (see above).
    return None if strict else self._project_directory


  def _CargoWorkspaceRoot( self, directory ):
    """Returns the root directory of the cargo workspace containing
    |directory|, according to `cargo locate-project --workspace`, or None if
    cargo isn't available or can't find one."""
    directory = str( directory )
    if directory in self._cargo_workspace_roots:
      return self._cargo_workspace_roots[ directory ]

    root = None
    if self._cargo_path and os.path.isdir( directory ):
      try:
        handle = utils.SafePopen( [ self._cargo_path,
                                    'locate-project',
                                    '--workspace',
                                    '--message-format',
                                    'plain' ],
                                  cwd = directory,
                                  env = self.GetServerEnvironment(),
                                  stdin_windows = PIPE,
                                  stdout = PIPE,
                                  stderr = PIPE )
        try:
          stdout, stderr = handle.communicate(
            timeout = CARGO_LOCATE_PROJECT_TIMEOUT )
        except subprocess.TimeoutExpired:
          handle.kill()
          handle.communicate()
          raise
        if handle.returncode == 0:
          manifest = utils.ToUnicode( stdout ).strip()
          if manifest:
            root = os.path.dirname( manifest )
        else:
          LOGGER.debug( 'cargo locate-project failed in %s: %s',
                        directory,
                        utils.ToUnicode( stderr ).strip() )
      except ( OSError, subprocess.TimeoutExpired ):
        LOGGER.exception( 'Unable to run cargo locate-project in %s',
                          directory )

    self._cargo_workspace_roots[ directory ] = root
    return root


  def ServerIsReady( self ):
    # Only ready once rust-analyzer has finished loading the workspace (or
    # failed to). Until then, requests (e.g. completions) can return incomplete
    # results which aren't marked as such, and so would be cached.
    return super().ServerIsReady() and self._server_ready


  def SupportedFiletypes( self ):
    return [ 'rust' ]


  def GetTriggerCharacters( self, server_trigger_characters ):
    # The trigger characters supplied by RA ('.' and ':') are worse than ycmd's
    # own semantic triggers ('.' and '::') so we ignore them.
    return []


  def ExtraDebugItems( self, request_data ):
    return [
      responses.DebugInfoItem( 'Project State', self._server_progress ),
      responses.DebugInfoItem( 'Version', _GetRAVersion( self._ra_path ) ),
      responses.DebugInfoItem( 'Rust Root', self._rust_root )
    ]


  def HandleNotificationInPollThread( self, notification ):
    if notification[ 'method' ] == 'experimental/serverStatus':
      params = notification[ 'params' ]
      # Report health (ok/warning/error), whether it's still loading, and any
      # message, e.g. "ok - loading" or "error - <why it can't load>".
      self._server_progress = params[ 'health' ]
      if params[ 'quiescent' ]:
        self._server_ready = True
      else:
        self._server_progress += ' - loading'
      if params.get( 'message' ):
        self._server_progress += ' - ' + params[ 'message' ]
    if notification[ 'method' ] == 'window/showMessage':
      if ( notification[ 'params' ][ 'message' ] ==
           'rust-analyzer failed to discover workspace' ):
        self._server_progress = 'error'
        self._server_ready = True

    super().HandleNotificationInPollThread( notification )


  def ConvertNotificationToMessage( self, request_data, notification ):
    if notification[ 'method' ] == 'experimental/serverStatus':
      message = notification[ 'params' ][ 'health' ]
      if message != 'ok' and notification[ 'params' ][ 'message' ] is not None:
        message += ' - ' + notification[ 'params' ][ 'message' ]
      return responses.BuildDisplayMessageResponse(
        f'Initializing Rust completer: { message }' )
    # TODO: Once rustup catches up, we should drop this notification.
    if notification[ 'method' ] == 'rust-analyzer/status':
      message = notification[ 'params' ]
      if message != 'invalid': # RA produces a better message for `invalid`
        return responses.BuildDisplayMessageResponse(
          f'Initializing Rust completer: { message }' )
    return super().ConvertNotificationToMessage( request_data, notification )


  def GetType( self, request_data ):
    try:
      hover_response = self.GetHoverResponse( request_data )[ 'value' ]
    except language_server_completer.NoHoverInfoException:
      raise RuntimeError( 'Unknown type.' )

    # rust-analyzer's hover format looks like this:
    #
    # ```rust
    # namespace
    # ```
    #
    # ```rust
    # type info
    # ```
    #
    # ---
    # docstring
    #
    # To extract the type info, we take everything up to `---` line,
    # then find the last occurence of "```" as the end index and "```rust"
    # as the start index and return the slice.
    hover_response = hover_response.split( '\n---\n', 2 )[ 0 ]
    start = hover_response.rfind( '```rust\n' ) + len( '```rust\n' )
    end = hover_response.rfind( '\n```' )
    return responses.BuildDisplayMessageResponse( hover_response[ start:end ] )


  def GetDoc( self, request_data ):
    try:
      hover_response = self.GetHoverResponse( request_data )
    except language_server_completer.NoHoverInfoException:
      raise RuntimeError( 'No documentation available.' )

    # rust-analyzer's hover is markdown. Return it as such, so that clients can
    # highlight it (including the fenced rust code blocks).
    return responses.BuildDetailedInfoResponse( hover_response[ 'value' ],
                                                filetype = 'markdown' )


  def BuildDetailedDiagnostic( self, diagnostic ):
    # For diagnostics from cargo check, rust-analyzer supplies rustc's full
    # rendered output (including notes, help and source snippets) in
    # data.rendered, which is much more useful than the summary message.
    rendered = ( diagnostic.get( 'data' ) or {} ).get( 'rendered' )
    if rendered:
      return rendered
    return super().BuildDetailedDiagnostic( diagnostic )


  def ExtraCapabilities( self ):
    return {
      'experimental': { 'statusNotification': True,
                        'serverStatusNotification': True },
      'workspace': { 'configuration': True }
    }


  def GetCustomSubcommands( self ):
    return {
      'ExpandMacro': (
        lambda self, request_data, args: self._ExpandMacro( request_data )
      ),
      'RebuildProcMacros': (
        lambda self, request_data, args: self._RebuildProcMacros( request_data )
      ),
    }


  def _ExpandMacro( self, request_data ):
    if not self.ServerIsReady():
      raise RuntimeError( 'Server is initializing. Please wait.' )

    self._UpdateServerWithFileContents( request_data )

    request_id = self.GetConnection().NextRequestId()
    message = lsp.BuildRequest( request_id, 'rust-analyzer/expandMacro', {
      'textDocument': lsp.TextDocumentIdentifier( request_data ),
      'position': lsp.Position( request_data[ 'line_num' ],
                                request_data[ 'line_value' ],
                                request_data[ 'column_codepoint' ] ),
    } )
    response = self.GetConnection().GetResponse(
      request_id,
      message,
      language_server_completer.REQUEST_TIMEOUT_COMMAND )[ 'result' ]

    if not response:
      raise RuntimeError( 'No macro expansion available.' )

    # Same format as rust-analyzer's VS Code extension, so that it's valid Rust
    return responses.BuildDetailedInfoResponse(
      f'// Recursive expansion of { response[ "name" ] } macro\n'
      f'// { "=" * ( len( response[ "name" ] ) + 32 ) }\n'
      f'\n'
      f'{ response[ "expansion" ] }' )


  def _RebuildProcMacros( self, request_data ):
    if not self.ServerIsReady():
      raise RuntimeError( 'Server is initializing. Please wait.' )

    request_id = self.GetConnection().NextRequestId()
    message = lsp.BuildRequest( request_id,
                                'rust-analyzer/rebuildProcMacros',
                                None )
    self.GetConnection().GetResponse(
      request_id,
      message,
      language_server_completer.REQUEST_TIMEOUT_COMMAND )
    return responses.BuildDisplayMessageResponse( 'Rebuilt proc macros' )


  def WorkspaceConfigurationResponse( self, request ):
    assert len( request[ 'params' ][ 'items' ] ) == 1
    return [ self._settings.get( 'ls', {} ).get( 'rust-analyzer' ) ]
