# Copyright (C) 2026 ycmd contributors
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

import os
from unittest import TestCase
from unittest.mock import patch, MagicMock

from ycmd.completers.language_server import language_server_completer as lsc
from ycmd.tests.language_server import MockConnection
from ycmd.tests.test_utils import UnixOnly


class WatchdogHandlerTest( TestCase ):
  def test_WatchdogHandler_FiltersByBasename( self ):
    from watchdog.events import FileModifiedEvent
    server = MagicMock()
    globs = [ '/proj/crates/a/**/*.rs', '/proj/crates/a/**/Cargo.{toml,lock}' ]
    handler = lsc.WatchdogHandler( server, globs )

    for path, expected in [ ( '/proj/crates/a/src/lib.rs', True ),
                            ( '/proj/crates/a/Cargo.lock', True ),
                            ( '/proj/crates/a/x.log', False ),
                            ( '/proj/target/tmp/y.rs', False ) ]:
      server.reset_mock()
      handler.dispatch( FileModifiedEvent( path ) )
      assert server.GetConnection.called == expected, path


  def test_LanguageServerCompleter_ReRegisterReplacesObserver( self ):
    completer = lsc.LanguageServerConnection.__new__(
      lsc.LanguageServerConnection )
    observer = MagicMock()
    completer._observers = { 'id': observer, 'other': MagicMock() }
    completer._CancelWatchdogThreads( 'id' )
    assert list( completer._observers ) == [ 'other' ]
    observer.stop.assert_called_once()


  def test_WatchdogHandler_GlobSemantics( self ):
    from watchdog.events import FileModifiedEvent
    server = MagicMock()
    globs = [ '/proj/**/*.rs',
              '/proj/src/*.[ch]',
              '/proj/data/file[!0-9].txt',
              '/proj/a?c/x' ]
    handler = lsc.WatchdogHandler( server, globs )

    for path, expected in [
      # ** matches zero or more directories
      ( '/proj/lib.rs', True ),
      ( '/proj/a/b/c/lib.rs', True ),
      # * doesn't cross directories
      ( '/proj/src/sub/x.c', False ),
      ( '/proj/src/x.c', True ),
      ( '/proj/src/x.h', True ),
      ( '/proj/src/x.o', False ),
      # Negated character class
      ( '/proj/data/fileA.txt', True ),
      ( '/proj/data/file1.txt', False ),
      # ? matches exactly one character, but not a separator
      ( '/proj/abc/x', True ),
      ( '/proj/a/c/x', False ),
      # Case-insensitive, as watchdog's PatternMatchingEventHandler was
      ( '/PROJ/Src/X.C', True ),
    ]:
      with self.subTest( path = path ):
        server.reset_mock()
        handler.dispatch( FileModifiedEvent( path ) )
        assert server.GetConnection.called == expected, path


  def test_WatchdogHandler_WindowsSeparators( self ):
    from watchdog.events import FileModifiedEvent
    server = MagicMock()
    with patch.object( lsc.os, 'sep', '\\' ), \
         patch.object( lsc.os, 'altsep', '/' ):
      # As built by os.path.join on Windows
      handler = lsc.WatchdogHandler( server, [ 'C:\\proj\\**/*.rs' ] )
      for path, expected in [ ( 'C:\\proj\\src\\lib.rs', True ),
                              ( 'c:\\Proj\\lib.rs', True ),
                              ( 'C:/proj/src/lib.rs', True ),
                              ( 'C:\\other\\lib.rs', False ) ]:
        with self.subTest( path = path ):
          server.reset_mock()
          handler.dispatch( FileModifiedEvent( path ) )
          assert server.GetConnection.called == expected, path


  @UnixOnly
  def test_LanguageServerConnection_RegisterWatchers( self ):
    connection = MockConnection()
    connection._project_directory = '/proj'
    connection._watchdog_factory = MagicMock()
    with patch.object( lsc, 'Observer' ) as observer, \
         patch.object( connection, 'SendResponse' ):
      connection._HandleDynamicRegistrations( {
        'id': 1,
        'params': { 'registrations': [ {
          'id': 'watchers',
          'method': 'workspace/didChangeWatchedFiles',
          'registerOptions': { 'watchers': [
            { 'globPattern': '**/*.rs' },
            { 'globPattern': { 'baseUri': 'file:///other',
                               'pattern': '*.toml' } },
            { 'globPattern': { 'baseUri': { 'uri': 'file:///folder',
                                            'name': 'folder' },
                               'pattern': '**/*.lock' } },
            { 'globPattern': { 'baseUri': 'not a uri',
                               'pattern': '*.x' } },
          ] }
        } ] }
      } )

      connection._watchdog_factory.assert_called_once_with( [
        os.path.join( '/proj', '**/*.rs' ),
        os.path.join( '/other', '*.toml' ),
        os.path.join( '/folder', '**/*.lock' ),
      ] )
      assert list( connection._observers ) == [ 'watchers' ]
      observer.return_value.start.assert_called_once()
