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


from hamcrest import assert_that, equal_to, has_entries
from unittest import TestCase
from unittest.mock import patch

from ycmd.wsgi_server import StoppableWSGIServer


class WsgiServerTest( TestCase ):
  @patch( 'socket.getfqdn', side_effect = AssertionError( 'getfqdn called' ) )
  def test_StoppableWSGIServer_DoesNotLookUpHostName( self, *args ):
    # The reverse DNS lookup can take a long time, and we aren't listening
    # until it's done
    server = StoppableWSGIServer( lambda environ, start_response: [],
                                  '127.0.0.1',
                                  0 )
    try:
      port = server.server_address[ 1 ]
      assert_that( server.server_name, equal_to( '127.0.0.1' ) )
      assert_that( server.server_port, equal_to( port ) )
      assert_that( server.base_environ, has_entries( {
        'SERVER_NAME': '127.0.0.1',
        'SERVER_PORT': str( port ),
      } ) )
    finally:
      server.server_close()
