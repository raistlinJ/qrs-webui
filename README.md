# MIDI to QRS Player Web UI

A Flask-based web application for uploading MIDI files and converting them to QRS Piano CD compatible WAV files.

## Features

- Upload MIDI files (.mid, .midi) and WAV files
- Convert MIDI to QRS-compatible WAV format (44.1kHz, 16-bit, mono)
- Play audio through system speakers
- Manage uploaded files (play, delete)
- Clean, modern web interface

## QRS Piano CD Format

QRS Piano CDs use standard WAV audio files with the following specifications:
- **Sample Rate:** 44.1 kHz
- **Bit Depth:** 16-bit
- **Channels:** Mono (single channel)
- **Format:** PCM WAV

The app converts MIDI files using TiMidity++ with these specifications to create QRS-compatible WAV files.

## Requirements

- Python 3.8+
- **TiMidity++** (for MIDI to audio conversion)
- **Sox** (optional, for guaranteed QRS format compliance)

## Installation

1. Create a virtual environment (optional but recommended):

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

## Setup

### Install TiMidity++

**macOS:**
```bash
brew install timidity
```

**Ubuntu/Debian Linux:**
```bash
sudo apt install timidity
```

**Fedora:**
```bash
sudo dnf install timidity++
```

### Install Sox (optional, for better format control)

**macOS:**
```bash
brew install sox
```

**Ubuntu/Debian Linux:**
```bash
sudo apt install sox
```

## Running the Application

```bash
python app.py
```

Open your browser to: http://localhost:5000

## How It Works

1. Upload a MIDI file via the web interface
2. Click "Convert to QRS" to create a QRS-compatible WAV file
3. The WAV file is saved in the `qrs/` folder
4. Copy the WAV file to your QRS piano CD or USB drive

## API Endpoints

### Upload & Playback
- `POST /api/upload` - Upload a MIDI or WAV file
- `POST /api/play/<file_id>` - Start playing a file
- `POST /api/stop` - Stop playback
- `GET /api/status` - Get current playback status
- `GET /api/files` - List all uploaded files
- `DELETE /api/files/<file_id>` - Delete a file

### QRS Conversion
- `POST /api/qrs/<file_id>` - Convert MIDI to QRS WAV format
- `GET /api/qrs/files` - List all QRS WAV files

## Notes

- QRS WAV files are saved in the `qrs/` folder
- You can copy these WAV files directly to a CD for use with your QRS piano
- The app uses TiMidity++ built-in instruments for MIDI conversion
