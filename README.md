# ABR Encore (une fois)

*Mesdames, messieurs, à votre demande répétée…*

A tool to replay HLS or DASH streams from archive/trace files. 

Its main purpose is to simulate live streams from media content that was captured in trace files such as HAR files (HTTP Archive - using browser tools like Chrome DevTools or Fiddler), or Proxyman log files.

## Features

### Core Web Service
- **Multiple format support**: HAR files, Proxyman logs, and other formats supported by the `trace-shrink` library
- **Automatic stream detection**: Automatically detects HLS (.m3u8) or DASH (.mpd) streams in trace files
- **Two replay modes**:
  - `time`: Replays the stream according to the original timeline (respects original timing)
  - `next`: Returns each manifest in sequence without time constraints
- **Standardized endpoints**: `/stream.mpd` and `/stream.m3u8` for easy player integration
- **Original response preservation**: Maintains original headers and response codes
- **Debug support**: Detailed logging and debug modes

### REST API
- **Stream information**: Get details about loaded streams, entry counts, and manifest URLs
- **Stream control**: Change replay modes, restart streams, and monitor status
- **Navigation**: Jump to specific entries by index, ID, or timestamp
- **Remote loading**: Load new trace files from URLs during runtime
- **Real-time status**: Monitor current playback position and stream state

### CLI Interface
- **Server management**: Start, stop, and monitor server instances
- **Stream navigation**: Advanced goto commands with multiple targeting options
- **Live monitoring**: Real-time log tailing and status checking
- **Batch operations**: Manage multiple streams and configurations
- **Debug tools**: Enhanced logging and troubleshooting capabilities

The tool relies on the `trace-shrink` library to parse archive files and extract streaming information.

## Installation

### Using uv (recommended)

```bash
# Clone the repository
git clone <wherever-you-are-getting-this-from>
cd abr-encore

# Install dependencies with uv
uv sync

# Install in development mode
uv pip install -e .
```

### Using pip

```bash
# Clone the repository
git clone https://github.com/your-username/abr-encore.git
cd abr-encore

# Install dependencies
pip install -e .
```

## Usage

ABR Encore provides two interfaces: a simple script mode and an advanced CLI.


### CLI (`encore` command)

The simplest method to get started is to use the `encore` CLI interface.

#### CLI commands (encore)

- **`start`**: Start the stream replay server
- **`stop`**: Stop the running server
- **`status`**: Show current server status
- **`info`**: Display stream information
- **`url`**: Get the appropriate stream URL for your player
- **`restart`**: Reset the stream to its initial state
- **`mode`**: Change the replay mode
- **`goto`**: Navigate to specific positions in the stream
- **`manifests`**: List all available manifest URLs
- **`logs tail`**: Follow server logs in real-time

#### Examples

```bash
# Start the server
encore start samples/telus-dash.har

# Start with specific options
encore start samples/telus-dash.har --port 8080 --mode next --debug

# Get the stream URL
encore url

# Check server status
encore status

# Get stream information
encore info

# Stop the server
encore stop

# Restart the stream
encore restart

# Change replay mode
encore mode --mode next

# Jump to specific entries
encore goto --index 10
encore goto --time "18:52:05"
encore goto --plus 5
encore goto --next

# View available manifests
encore manifests

# View logs
encore logs tail
```

### Stream URLs

Once the server is running, access the stream using:

- **HLS**: `http://localhost:8050/stream.m3u8`
- **DASH**: `http://localhost:8050/stream.mpd`

Those will redirect you to the path that was used in the original stream. You can also use that path directly if you prefer.

### With Python 

If you don't want to use the CLI, you can use the `main.py` script.

```
positional arguments:
  trace_file            Path to the trace file

options:
  -h, --help            Show this help message and exit
  --port PORT           Port to run the server on (default: 8050)
  --host HOST           Host to run the server on (default: 127.0.0.1)
  --mode {time,next}    Replay mode: 'time' (respect original timing) or 'next' (sequential) (default: time)
```

#### Examples

```bash
# Basic usage
python main.py samples/telus-dash.har

# Specify port and mode
python main.py samples/telus-dash.har --port 8080 --mode next --host 0.0.0.0

# Show help
python main.py --help
```

### API Endpoints

Whether using the CLI or the Python script, the server provides a comprehensive REST API to interact with the replay server.

#### Stream Information
- `GET /api/info` - Get stream information (file path, type, entry counts)
- `GET /api/status` - Get current replay status
- `GET /api/manifests` - List all available manifest URLs

#### Stream Control
- `POST /api/mode/{mode}` - Set replay mode (`time` or `next`)
- `POST /api/restart` - Reset stream to initial state
- `POST /api/goto` - Jump to specific entry (supports `index`, `id`, `time`, `plus` parameters)
- `POST /api/load` - Load a new trace file from URL

#### Examples

```bash
# Jump to entry by index
curl -X POST "http://localhost:8050/api/goto?index=10"

# Jump by relative position
curl -X POST "http://localhost:8050/api/goto?plus=5"

# Jump to specific time (multiple formats supported)
curl -X POST "http://localhost:8050/api/goto?time=18:52:05"
curl -X POST "http://localhost:8050/api/goto?time=2023-01-01T12:00:00.000Z"

# Load new file from URL
curl -X POST "http://localhost:8050/api/load?url=https://example.com/trace.har"
```


## Troubleshooting

### Common Issues

1. **"No manifest URLs found"**: Ensure your trace file contains streaming requests
2. **Server already running**: Use `encore stop` to stop the existing server
3. **Time navigation fails**: Verify timestamp format (ISO8601, RFC 2822, or HH:MM:SS)

### Log Files

Logs are stored in `~/.abr_encore/server_stdout.log`. Use `encore logs tail` to monitor in real-time.

## License

MIT
