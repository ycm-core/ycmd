# Copyright (C) 2020 ycmd contributors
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

from wsgiref.simple_server import WSGIServer, WSGIRequestHandler
from socketserver import ThreadingMixIn, TCPServer


class StoppableWSGIServer( ThreadingMixIn, WSGIServer ):
  daemon_threads = False

  def __init__( self, app, host, port ):
    super().__init__( ( host, port ), WSGIRequestHandler )
    self.set_app( app )


  def server_bind( self ):
    # HTTPServer.server_bind looks up the host's fully qualified name with
    # socket.getfqdn, which does a reverse DNS lookup. That can take many
    # seconds (e.g. on macOS CI runners), and we aren't listening until it's
    # done. We only use the name for the 'serving on' message and the WSGI
    # environment, so use the host we were given.
    TCPServer.server_bind( self )
    self.server_name, self.server_port = self.server_address[ : 2 ]
    self.setup_environ()
