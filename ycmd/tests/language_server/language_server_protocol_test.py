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

from ycmd.completers.language_server import language_server_protocol as lsp
from hamcrest import ( assert_that, equal_to, calling, has_entries, has_entry,
                       is_not, raises )
from unittest import TestCase
from ycmd.tests.test_utils import UnixOnly, WindowsOnly


class LanguageServerProtocolTest( TestCase ):
  def test_ServerFileStateStore_RetrieveDelete( self ):
    store = lsp.ServerFileStateStore()

    # New state object created
    file1_state = store[ 'file1' ]
    assert_that( file1_state.version, equal_to( 0 ) )
    assert_that( file1_state.checksum, equal_to( None ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.CLOSED ) )

    # Retrieve again unchanged
    file1_state = store[ 'file1' ]
    assert_that( file1_state.version, equal_to( 0 ) )
    assert_that( file1_state.checksum, equal_to( None ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.CLOSED ) )

    # Retrieve/create another one (we don't actually open this one)
    file2_state = store[ 'file2' ]
    assert_that( file2_state.version, equal_to( 0 ) )
    assert_that( file2_state.checksum, equal_to( None ) )
    assert_that( file2_state.state, equal_to( lsp.ServerFileState.CLOSED ) )

    # Checking for refresh on closed file is no-op
    assert_that( file1_state.GetSavedFileAction( 'blah' ),
                 equal_to( lsp.ServerFileState.NO_ACTION ) )
    assert_that( file1_state.version, equal_to( 0 ) )
    assert_that( file1_state.checksum, equal_to( None ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.CLOSED ) )


    # Checking the next action progresses the state
    assert_that( file1_state.GetDirtyFileAction( 'test contents' ),
                 equal_to( lsp.ServerFileState.OPEN_FILE ) )
    assert_that( file1_state.version, equal_to( 1 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Replacing the same file is no-op
    assert_that( file1_state.GetDirtyFileAction( 'test contents' ),
                 equal_to( lsp.ServerFileState.NO_ACTION ) )
    assert_that( file1_state.version, equal_to( 1 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Changing the file creates a new version
    assert_that( file1_state.GetDirtyFileAction( 'test contents changed' ),
                 equal_to( lsp.ServerFileState.CHANGE_FILE ) )
    assert_that( file1_state.version, equal_to( 2 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Replacing the same file is no-op
    assert_that( file1_state.GetDirtyFileAction( 'test contents changed' ),
                 equal_to( lsp.ServerFileState.NO_ACTION ) )
    assert_that( file1_state.version, equal_to( 2 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Checking for refresh without change is no-op
    assert_that( file1_state.GetSavedFileAction( 'test contents changed' ),
                 equal_to( lsp.ServerFileState.NO_ACTION ) )
    assert_that( file1_state.version, equal_to( 2 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Changing the same file is a new version
    assert_that( file1_state.GetDirtyFileAction(
                   'test contents changed again' ),
                 equal_to( lsp.ServerFileState.CHANGE_FILE ) )
    assert_that( file1_state.version, equal_to( 3 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Checking for refresh with change is a new version
    assert_that( file1_state.GetSavedFileAction( 'test changed back' ),
                 equal_to( lsp.ServerFileState.CHANGE_FILE ) )
    assert_that( file1_state.version, equal_to( 4 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Closing an open file progressed the state
    assert_that( file1_state.GetFileCloseAction(),
                 equal_to( lsp.ServerFileState.CLOSE_FILE ) )
    assert_that( file1_state.version, equal_to( 4 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.CLOSED ) )

    # Replacing a closed file opens it
    assert_that( file1_state.GetDirtyFileAction( 'test contents again2' ),
                 equal_to( lsp.ServerFileState.OPEN_FILE ) )
    assert_that( file1_state.version, equal_to( 1 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # Closing an open file progressed the state
    assert_that( file1_state.GetFileCloseAction(),
                 equal_to( lsp.ServerFileState.CLOSE_FILE ) )
    assert_that( file1_state.version, equal_to( 1 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.CLOSED ) )

    # You can del a closed file
    del store[ file1_state.filename ]

    # Replacing a del'd file opens it again
    file1_state = store[ 'file1' ]
    assert_that( file1_state.GetDirtyFileAction( 'test contents again3' ),
                 equal_to( lsp.ServerFileState.OPEN_FILE ) )
    assert_that( file1_state.version, equal_to( 1 ) )
    assert_that( file1_state.checksum, is_not( equal_to( None ) ) )
    assert_that( file1_state.state, equal_to( lsp.ServerFileState.OPEN ) )

    # You can del an open file (though you probably shouldn't)
    del store[ file1_state.filename ]

    # Closing a closed file is a noop
    assert_that( file2_state.GetFileCloseAction(),
                 equal_to( lsp.ServerFileState.NO_ACTION ) )
    assert_that( file2_state.version, equal_to( 0 ) )
    assert_that( file2_state.checksum, equal_to( None ) )
    assert_that( file2_state.state, equal_to( lsp.ServerFileState.CLOSED ) )


  def test_DidOpenTextDocument_LanguageId( self ):
    file_state = lsp.ServerFileState( '/foo/bar.robot' )
    file_state.GetDirtyFileAction( 'contents' )
    message = lsp.DidOpenTextDocument( file_state,
                                       'robotframework',
                                       'contents' )
    assert_that( lsp.Parse( message.split( b'\r\n\r\n', 1 )[ 1 ] ),
                 has_entry( 'params', has_entry( 'textDocument', has_entries( {
                   'languageId': 'robotframework',
                   'text': 'contents',
                   'version': file_state.version,
                 } ) ) ) )


  @UnixOnly
  def test_UriToFilePath_Unix( self ):
    assert_that( calling( lsp.UriToFilePath ).with_args( 'test' ),
                 raises( lsp.InvalidUriException ) )

    assert_that( lsp.UriToFilePath( 'file:/usr/local/test/test.test' ),
                 equal_to( '/usr/local/test/test.test' ) )
    assert_that( lsp.UriToFilePath( 'file:///usr/local/test/test.test' ),
                 equal_to( '/usr/local/test/test.test' ) )
    assert_that( lsp.UriToFilePath( 'file:///usr/local/test%23foo/test.test' ),
                 equal_to( '/usr/local/test#foo/test.test' ) )


  @WindowsOnly
  def test_UriToFilePath_Windows( self ):
    assert_that( calling( lsp.UriToFilePath ).with_args( 'test' ),
                 raises( lsp.InvalidUriException ) )

    assert_that( lsp.UriToFilePath( 'file:c:/usr/local/test/test.test' ),
                 equal_to( 'C:\\usr\\local\\test\\test.test' ) )
    assert_that( lsp.UriToFilePath( 'file:c%3a/usr/local/test/test.test' ),
                 equal_to( 'C:\\usr\\local\\test\\test.test' ) )
    assert_that( lsp.UriToFilePath( 'file:c%3A/usr/local/test/test.test' ),
                 equal_to( 'C:\\usr\\local\\test\\test.test' ) )
    assert_that( lsp.UriToFilePath( 'file:///c:/usr/local/test/test.test' ),
                 equal_to( 'C:\\usr\\local\\test\\test.test' ) )
    assert_that( lsp.UriToFilePath( 'file:///c%3a/usr/local/test/test.test' ),
                 equal_to( 'C:\\usr\\local\\test\\test.test' ) )
    assert_that( lsp.UriToFilePath( 'file:///c%3A/usr/local/test/test.test' ),
                 equal_to( 'C:\\usr\\local\\test\\test.test' ) )


  @UnixOnly
  def test_FilePathToUri_Unix( self ):
    assert_that( lsp.FilePathToUri( '/usr/local/test/test.test' ),
                 equal_to( 'file:///usr/local/test/test.test' ) )


  @WindowsOnly
  def test_FilePathToUri_Windows( self ):
    assert_that( lsp.FilePathToUri( 'C:\\usr\\local\\test\\test.test' ),
                 equal_to( 'file:///C:/usr/local/test/test.test' ) )


  def test_CodepointsToUTF16CodeUnitsAndReverse( self ):
    for line_value, codepoints, code_units in [ ( '', 0, 0 ),
        ( 'abcdef', 1, 1 ),
        ( 'abcdef', 2, 2 ),
        ( 'abc', 4, 4 ),
        ( '😉test', len( '😉' ), 2 ),
        ( '😉', len( '😉' ), 2 ),
        ( '😉test', len( '😉' ) + 1, 3 ),
        ( 'te😉st', 1, 1 ),
        ( 'te😉st', 2 + len( '😉' ) + 1, 5 ),
    ]:
      with self.subTest( line_value = line_value,
                         codepoints = codepoints,
                         code_units = code_units ):
        assert_that( lsp.CodepointsToUTF16CodeUnits( line_value, codepoints ),
                     equal_to( code_units ) )
        assert_that( lsp.UTF16CodeUnitsToCodepoints( line_value, code_units ),
                     equal_to( codepoints ) )


  def test_EndPosition( self ):
    for contents, line, character in [
        ( '', 0, 0 ),
        ( 'abc', 0, 3 ),
        ( 'abc\n', 1, 0 ),
        ( 'a\nbc', 1, 2 ),
        ( 'a\r\nbc', 1, 2 ),
        ( 'a\n\n', 2, 0 ),
        ( '😉', 0, 2 ),
        ( 'x\nte😉st', 1, 6 ),
    ]:
      with self.subTest( contents = contents ):
        assert_that( lsp.EndPosition( contents ),
                     equal_to( { 'line': line, 'character': character } ) )


  def test_ServerFileState_PreviousEndPosition( self ):
    file_state = lsp.ServerFileState( '/foo/bar' )

    # Opening: the server had nothing before.
    assert_that( file_state.GetDirtyFileAction( 'a\nbc' ),
                 equal_to( lsp.ServerFileState.OPEN_FILE ) )
    assert_that( file_state.previous_end_position,
                 equal_to( { 'line': 0, 'character': 0 } ) )

    # Change: the previous end is the end of what we last sent.
    assert_that( file_state.GetDirtyFileAction( '😉' ),
                 equal_to( lsp.ServerFileState.CHANGE_FILE ) )
    assert_that( file_state.previous_end_position,
                 equal_to( { 'line': 1, 'character': 2 } ) )

    # No change: nothing is sent, so the previous end is unchanged.
    assert_that( file_state.GetDirtyFileAction( '😉' ),
                 equal_to( lsp.ServerFileState.NO_ACTION ) )
    assert_that( file_state.previous_end_position,
                 equal_to( { 'line': 1, 'character': 2 } ) )

    # Saved file differs from the last version sent.
    assert_that( file_state.GetSavedFileAction( 'xyz\n' ),
                 equal_to( lsp.ServerFileState.CHANGE_FILE ) )
    assert_that( file_state.previous_end_position,
                 equal_to( { 'line': 0, 'character': 2 } ) )

    # Another change
    assert_that( file_state.GetDirtyFileAction( 'xyz\nw' ),
                 equal_to( lsp.ServerFileState.CHANGE_FILE ) )
    assert_that( file_state.previous_end_position,
                 equal_to( { 'line': 1, 'character': 0 } ) )


  def test_DidChangeTextDocument_FullAndIncremental( self ):
    def Change( message ):
      body = message.split( b'\r\n\r\n', 1 )[ 1 ]
      return lsp.Parse( body )[ 'params' ][ 'contentChanges' ]

    file_state = lsp.ServerFileState( '/foo/bar' )
    file_state.GetDirtyFileAction( 'line one\nline 😉' )
    file_state.GetDirtyFileAction( 'new' )

    # Full sync: whole document, no range
    assert_that( Change( lsp.DidChangeTextDocument( file_state, 'new' ) ),
                 equal_to( [ { 'text': 'new' } ] ) )

    # Incremental sync: whole document, replacing the whole previous document
    assert_that(
      Change( lsp.DidChangeTextDocument( file_state,
                                         'new',
                                         incremental = True ) ),
      equal_to( [ {
        'text': 'new',
        'range': {
          'start': { 'line': 0, 'character': 0 },
          'end': { 'line': 1, 'character': 7 },
        }
      } ] ) )
