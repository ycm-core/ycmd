# Copyright (C) 2021 ycmd contributors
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

from hamcrest import assert_that, contains_exactly, equal_to, has_entry
from unittest.mock import patch
from unittest import TestCase
import contextlib
from pathlib import Path

from ycmd.completers.language_server.language_server_completer import (
    LanguageServerConnectionTimeout )
from ycmd.tests.rust import ( PathToTestFile,
                              IsolatedYcmd,
                              StartRustCompleterServerInDirectory )
from ycmd.tests.test_utils import ( BuildRequest,
                                    MockProcessTerminationTimingOut,
                                    WaitUntilCompleterServerReady,
                                    TemporaryTestDir )

from ycmd import handlers


def AssertRustCompleterServerIsRunning( app, is_running ):
  request_data = BuildRequest( filetype = 'rust' )
  assert_that( app.post_json( '/debug_info', request_data ).json,
               has_entry(
                 'completer',
                 has_entry( 'servers', contains_exactly(
                   has_entry( 'is_running', is_running )
                 ) )
               ) )


class ServerManagementTest( TestCase ):
  @IsolatedYcmd()
  def test_ServerManagement_RestartServer( self, app ):
    filepath = PathToTestFile( 'common', 'src', 'main.rs' )
    StartRustCompleterServerInDirectory( app, filepath )

    AssertRustCompleterServerIsRunning( app, True )

    app.post_json(
      '/run_completer_command',
      BuildRequest(
        filepath = filepath,
        filetype = 'rust',
        command_arguments = [ 'RestartServer' ],
      ),
    )

    WaitUntilCompleterServerReady( app, 'rust' )

    AssertRustCompleterServerIsRunning( app, True )


  @IsolatedYcmd()
  @patch( 'shutil.rmtree', side_effect = OSError )
  @patch( 'ycmd.utils.WaitUntilProcessIsTerminated',
          MockProcessTerminationTimingOut )
  def test_ServerManagement_CloseServer_Unclean( self, app, *args ):
    StartRustCompleterServerInDirectory( app,
                                         PathToTestFile( 'common', 'src' ) )

    app.post_json(
      '/run_completer_command',
      BuildRequest(
        filetype = 'rust',
        command_arguments = [ 'StopServer' ]
      )
    )

    request_data = BuildRequest( filetype = 'rust' )
    assert_that( app.post_json( '/debug_info', request_data ).json,
                 has_entry(
                   'completer',
                   has_entry( 'servers', contains_exactly(
                     has_entry( 'is_running', False )
                   ) )
                 ) )


  @IsolatedYcmd()
  def test_ServerManagement_StopServerTwice( self, app ):
    StartRustCompleterServerInDirectory( app,
                                         PathToTestFile( 'common', 'src' ) )

    app.post_json(
      '/run_completer_command',
      BuildRequest(
        filetype = 'rust',
        command_arguments = [ 'StopServer' ],
      ),
    )

    AssertRustCompleterServerIsRunning( app, False )

    # Stopping a stopped server is a no-op
    app.post_json(
      '/run_completer_command',
      BuildRequest(
        filetype = 'rust',
        command_arguments = [ 'StopServer' ],
      ),
    )

    AssertRustCompleterServerIsRunning( app, False )


  @IsolatedYcmd()
  def test_ServerManagement_StartServer_Fails( self, app ):
    with patch( 'ycmd.completers.language_server.language_server_completer.'
                'LanguageServerConnection.AwaitServerConnection',
                side_effect = LanguageServerConnectionTimeout ):
      resp = app.post_json( '/event_notification',
                     BuildRequest(
                       event_name = 'FileReadyToParse',
                       filetype = 'rust',
                       filepath = PathToTestFile( 'common', 'src', 'main.rs' ),
                       contents = ""
                     ) )

      assert_that( resp.status_code, equal_to( 200 ) )

      request_data = BuildRequest( filetype = 'rust' )
      assert_that( app.post_json( '/debug_info', request_data ).json,
                   has_entry(
                     'completer',
                     has_entry( 'servers', contains_exactly(
                       has_entry( 'is_running', False )
                     ) )
                   ) )


@contextlib.contextmanager
def TemporaryProjectLayout( project_files ):
  import os
  with TemporaryTestDir() as project_dir:
    project_dir_path = Path( project_dir )
    for file, contents in project_files.items():
      file = project_dir_path / file
      os.makedirs( file.parent, exist_ok = True )
      file.write_text( contents )
    yield project_dir_path


class ProjectDetectionTest( TestCase ):
  @IsolatedYcmd()
  def test_ProjectDetection_CargoTomlFiles_None( self, app ):
    with TemporaryProjectLayout( {
      'src/main.rs': '',
      'src/foo/main.rs': '',
      'foo/main.rs': '',
    } ) as project_dir:
      StartRustCompleterServerInDirectory( app, project_dir )
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/main.rs',
                                           strict=True ),
        equal_to( None )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/foo/main.rs',
                                           strict=True ),
        equal_to( None )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'foo/main.rs',
                                           strict=True ),
        equal_to( None )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/main.rs',
                                           strict=False ),
        equal_to( str( project_dir / 'src' ) )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/foo/main.rs',
                                           strict=False ),
        equal_to( str( project_dir / 'src' ) )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'foo/main.rs',
                                           strict=False ),
        equal_to( str( project_dir / 'src' ) )
      )

  @IsolatedYcmd()
  def test_ProjectDetection_CargoTomlFiles_Justone( self, app ):
    with TemporaryProjectLayout( {
      'Cargo.toml': '',
      'src/main.rs': '',
      'src/foo/main.rs': '',
      'foo/main.rs': '',
    } ) as project_dir:
      StartRustCompleterServerInDirectory( app, project_dir )
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/main.rs' ),
        equal_to( str( project_dir ) )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/foo/main.rs' ),
        equal_to( str( project_dir ) )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'foo/main.rs' ),
        equal_to( str( project_dir ) )
      )

  @IsolatedYcmd()
  def test_ProjectDetection_CargoTomlFiles_Nogaps( self, app ):
    with TemporaryProjectLayout( {
      'Cargo.toml': '',
      'src/main.rs': '',
      'src/Cargo.toml': '',
      'src/foo/main.rs': '',
      'src/foo/Cargo.toml': '',
    } ) as project_dir:
      StartRustCompleterServerInDirectory( app, project_dir )
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/main.rs' ),
        equal_to( str( project_dir ) )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/foo/main.rs' ),
        equal_to( str( project_dir ) )
      )

  @IsolatedYcmd()
  def test_ProjectDetection_CargoTomlFiles_Gaps( self, app ):
    # This result is not ideal, but better in other tests/cases below
    # This is the "historical" behaviour
    with TemporaryProjectLayout( {
      'Cargo.toml': '',
      'src/foo/main.rs': '',
      'src/foo/Cargo.toml': '',
      'src/bar/main.rs': '',
      'src/bar/Cargo.toml': '',
    } ) as project_dir:
      StartRustCompleterServerInDirectory( app, project_dir )
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/foo/main.rs' ),
        equal_to( str( project_dir / 'src' / 'foo' ) )
      )
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'src/bar/main.rs' ),
        equal_to( str( project_dir / 'src' / 'bar' ) )
      )


  @IsolatedYcmd()
  def test_ProjectDetection_CargoLockFiles( self, app ):
    with self.subTest( 'justone' ):
      with TemporaryProjectLayout( {
        'Cargo.lock': '',
        'src/main.rs': '',
        'src/Cargo.toml': '',
        'src/foo/main.rs': '',
        'src/foo/Cargo.toml': '',
      } ) as project_dir:
        StartRustCompleterServerInDirectory( app, project_dir )
        completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
        assert_that(
          completer.GetWorkspaceForFilepath( project_dir / 'src/main.rs' ),
          equal_to( str( project_dir ) )
        )
        assert_that(
          completer.GetWorkspaceForFilepath( project_dir / 'src/foo/main.rs' ),
          equal_to( str( project_dir ) )
        )


  @IsolatedYcmd()
  def test_ProjectDetection_LockPrecedenceOverToml( self, app ):
    with TemporaryProjectLayout( {
      'Cargo.toml': '',
      'sub/Cargo.lock': '',
      'sub/Cargo.toml': '',
      'sub/src/main.rs': '',
      'other/Cargo.toml': '',
      'other/src/main.rs': '',
    } ) as project_dir:
      StartRustCompleterServerInDirectory( app, project_dir )
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      # The nearest Cargo.lock wins over the furthest Cargo.toml
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'sub/src/main.rs' ),
        equal_to( str( project_dir / 'sub' ) )
      )
      # Without a Cargo.lock, the furthest Cargo.toml is used
      assert_that(
        completer.GetWorkspaceForFilepath( project_dir / 'other/src/main.rs' ),
        equal_to( str( project_dir ) )
      )


  @IsolatedYcmd()
  def test_ProjectDetection_ManualProjectOverrideWithinPath( self, app ):
    with TemporaryProjectLayout( {
      'Cargo.lock': '',
      'Cargo.toml': '',
      'crates/a/Cargo.toml': '',
      'crates/a/src/lib.rs': '',
    } ) as project_dir:
      StartRustCompleterServerInDirectory( app, project_dir )
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      # A configured project_directory containing the file wins over the
      # Cargo.lock/Cargo.toml heuristics
      with patch.dict( completer._settings,
                       { 'project_directory': str( project_dir / 'crates' ) } ):
        assert_that(
          completer.GetWorkspaceForFilepath(
            project_dir / 'crates/a/src/lib.rs' ),
          equal_to( str( project_dir / 'crates' ) )
        )


  @IsolatedYcmd()
  def test_ProjectDetection_ManualProjectIgnoredOutside( self, app ):
    with TemporaryProjectLayout( {
      'crates/a/Cargo.toml': '',
      'crates/a/src/lib.rs': '',
      'tools/x/Cargo.toml': '',
      'tools/x/src/main.rs': '',
    } ) as project_dir:
      StartRustCompleterServerInDirectory( app, project_dir )
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      # A configured project_directory not containing the file is ignored
      with patch.dict( completer._settings,
                       { 'project_directory': str( project_dir / 'crates' ) } ):
        assert_that(
          completer.GetWorkspaceForFilepath(
            project_dir / 'tools/x/src/main.rs' ),
          equal_to( str( project_dir / 'tools' / 'x' ) )
        )


def Package( name, workspace = None ):
  manifest = ( '[package]\n'
               f'name = "{ name }"\n'
               'version = "0.1.0"\n'
               'edition = "2021"\n' )
  if workspace:
    manifest += f'workspace = "{ workspace }"\n'
  return manifest


CARGO_WORKSPACE_LAYOUT = {
  'Cargo.toml': '[workspace]\n'
                'resolver = "2"\n'
                'members = [ "crates/*" ]\n'
                'exclude = [ "excluded" ]\n',
  'crates/a/Cargo.toml': Package( 'a' ),
  'crates/a/src/lib.rs': '',
  'crates/a/src/deep/mod.rs': '',
  'crates/b/Cargo.toml': Package( 'b' ),
  'crates/b/src/lib.rs': '',
  # Not a member of the outer workspace, so it's its own project
  'excluded/Cargo.toml': Package( 'excluded' ),
  'excluded/src/lib.rs': '',
  # A member of a workspace which isn't in a parent directory
  'elsewhere/Cargo.toml': '[workspace]\n'
                          'resolver = "2"\n'
                          'members = [ "../pointer" ]\n',
  'pointer/Cargo.toml': Package( 'pointer', workspace = '../elsewhere' ),
  'pointer/src/lib.rs': '',
}


class CargoProjectDetectionTest( TestCase ):
  @IsolatedYcmd()
  def test_ProjectDetection_Cargo_Workspace( self, app ):
    with TemporaryProjectLayout( CARGO_WORKSPACE_LAYOUT ) as project_dir:
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      for filepath, workspace in [
        ( 'crates/a/src/lib.rs', '.' ),
        ( 'crates/a/src/deep/mod.rs', '.' ),
        ( 'crates/b/src/lib.rs', '.' ),
        ( 'excluded/src/lib.rs', 'excluded' ),
        ( 'pointer/src/lib.rs', 'elsewhere' ),
      ]:
        assert_that(
          completer.GetWorkspaceForFilepath( str( project_dir / filepath ),
                                             strict = True ),
          equal_to( str( ( project_dir / workspace ).resolve() ) ),
          filepath )


  @IsolatedYcmd()
  def test_ProjectDetection_Cargo_Cached( self, app ):
    with TemporaryProjectLayout( CARGO_WORKSPACE_LAYOUT ) as project_dir:
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      filepath = str( project_dir / 'crates/a/src/lib.rs' )
      expected = str( project_dir.resolve() )
      assert_that( completer.GetWorkspaceForFilepath( filepath ),
                   equal_to( expected ) )
      with patch( 'ycmd.utils.SafePopen' ) as popen:
        assert_that( completer.GetWorkspaceForFilepath( filepath ),
                     equal_to( expected ) )
        popen.assert_not_called()


  @IsolatedYcmd()
  def test_ProjectDetection_Cargo_NotAvailable( self, app ):
    # Without cargo, we fall back to looking for Cargo.lock/Cargo.toml, which
    # gets the excluded crate wrong
    with TemporaryProjectLayout( CARGO_WORKSPACE_LAYOUT ) as project_dir:
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      with patch.object( completer, '_cargo_path', None ):
        assert_that(
          completer.GetWorkspaceForFilepath(
            str( project_dir / 'excluded/src/lib.rs' ) ),
          equal_to( str( project_dir ) ) )


  @IsolatedYcmd()
  def test_ProjectDetection_Cargo_Fails( self, app ):
    # An invalid manifest: cargo fails, so we use the Cargo.toml heuristic
    with TemporaryProjectLayout( {
      'Cargo.toml': 'this is not toml',
      'src/main.rs': '',
    } ) as project_dir:
      completer = handlers._server_state.GetFiletypeCompleter( [ 'rust' ] )
      assert_that(
        completer.GetWorkspaceForFilepath( str( project_dir / 'src/main.rs' ) ),
        equal_to( str( project_dir ) ) )
