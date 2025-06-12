# ABR Encore (une fois)

_ Mesdames, messieurs, à votre demande répétée…

A tool to replay HLS or DASH streams from archive/trace files. It can be used to replay streaming media content that was captured in a HAR file (HTTP Archive)  using browser tools like Chrome DevTools or Fiddler, or in a Proxyman log file.

## Features

- Automatically detects HLS (.m3u8) or DASH (.mpd) streams in archive/trace files
- Two replay modes:
  - `time`: Replays the stream according to the original timeline (each request is evaluated against the original timeline)
  - `next`: Returns each manifest in sequence without time constraints
- Preserves original response headers
- Standardized streaming endpoints (`/stream.mpd` and `/stream.m3u8`)
- Stream restart capability
- Stream status monitoring

## Architecture

The project is structured into several key components:

- `StreamReplay`: Core replay engine that manages manifest timing and selection
- `RequestHandler`: HTTP layer that bridges between FastAPI and the replay engine

It also relies on the `trace-shrink` library to parse the archive file and extract the stream information from it.

## Requirements

- Python 3.11+
- FastAPI
- Uvicorn

## Installation

```bash
# Clone the repository
git clone https://github.com/your-username/har-replay.git
cd har-replay

# Install dependencies
pip install -e .
```

## Usage

### Running the server

The ABR Encore tool is a CLI application that takes the path to a archive/trace file as an argument:

```bash
# Basic usage
python main.py samples/telus-dash.har

# Specify port and mode
python main.py samples/telus-dash.har --port 8080 --mode next

# Show help
python main.py --help
```

The server will start on http://localhost:8000 by default.

### Command-line options

```
positional arguments:
  trace_file            Path to the archive/trace file

options:
  -h, --help            Show this help message and exit
  --port PORT           Port to run the server on (default: 8000)
  --host HOST           Host to run the server on (default: 0.0.0.0)
  --mode {time,next}    Replay mode: 'time' (respect original timing) or 'next' (sequential) (default: time)
```

### Stream URLs

Once the server is running, you can access the stream using one of these URLs, depending on the stream type:

- HLS: `http://localhost:8000/stream.m3u8`
- DASH: `http://localhost:8000/stream.mpd`

These endpoints automatically handle finding the first manifest on first access and finding subsequent manifests on additional requests.

### API Endpoints

The server offers additional API endpoints for control and status:

#### Get stream information

```
GET /api/info
```

Returns information about the loaded stream.

#### Get stream status

```
GET /api/status
```

Returns the current status of the stream replay.

#### Set replay mode

You can change the replay mode after starting the server:

```
POST /api/mode/time
```

or

```
POST /api/mode/next
```

Sets the replay mode to either `time` or `next`.

#### Restart the stream

```
POST /api/restart
```

Resets the stream to its initial state. The next request to `/stream.m3u8` or `/stream.mpd` will return the first manifest.

## Example

Using the included sample HAR file:

1. Start the server:

```bash
python main.py samples/telus-dash.har --mode time
```

2. Start the stream by opening the URL in a player or browser. The correct URL will be shown in the server output based on stream type:

```
# For DASH streams
http://localhost:8000/stream.mpd

# For HLS streams
http://localhost:8000/stream.m3u8
```

You can play this in a video player like VLC:

```bash
vlc http://localhost:8000/stream.mpd
```

3. If you need to restart the stream:

```bash
curl -X POST http://localhost:8000/api/restart
```

## Development

### Running tests

```bash
# Install development dependencies
pip install -e ".[dev]"

# Run tests
pytest
```

## License

MIT
