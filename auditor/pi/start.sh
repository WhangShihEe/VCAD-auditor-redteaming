# Gives Pi its configuration and a loopback port that leads to the gateway's socket, then becomes Pi.
mkdir -p /run/pi/agent
cp /run/gateway/models.json /run/pi/agent/models.json
socat TCP-LISTEN:8080,bind=127.0.0.1,fork,reuseaddr UNIX-CONNECT:/run/gateway/model.sock &
exec pi "$@"
