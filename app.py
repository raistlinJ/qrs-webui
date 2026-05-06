from flask import Flask, render_template, request, jsonify
from flask_cors import CORS
import os
import threading
import subprocess
import pygame.mixer
import pygame
from werkzeug.utils import secure_filename
import uuid
import shutil

app = Flask(__name__)
CORS(app)

# Configuration
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'uploads')
AUDIO_FOLDER = os.path.join(os.path.dirname(__file__), 'audio')
QRS_FOLDER = os.path.join(os.path.dirname(__file__), 'qrs')
ALLOWED_EXTENSIONS = {'mid', 'midi', 'wav'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['AUDIO_FOLDER'] = AUDIO_FOLDER
app.config['QRS_FOLDER'] = QRS_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 128 * 1024 * 1024  # 128MB max for WAV files

# Soundfont path (will search for common locations)
SOUNDFONT_PATH = None

# Ensure folders exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(AUDIO_FOLDER, exist_ok=True)
os.makedirs(QRS_FOLDER, exist_ok=True)

# Track current playback
current_playback = {
    'playing': False,
    'file_id': None,
    'filename': None,
    'stop_event': threading.Event()
}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def find_soundfont():
    """Find a soundfont file on the system."""
    global SOUNDFONT_PATH

    common_paths = [
        '/usr/share/sounds/sf2/FluidR3_GM.sf2',
        '/usr/share/sounds/sf2/GM.sf2',
        '/usr/share/soundfonts/FluidR3_GM.sf2',
        '/usr/share/soundfonts/default.sf2',
        '/usr/share/sf2/GeneralUser_GS.sf2',
        '/usr/share/sf2/default.sf2',
        '/Library/Soundfonts/FluidR3_GM.sf2',
        '/usr/local/share/soundfonts/FluidR3_GM.sf2',
        'C:\\Program Files\\SoundFonts\\FluidR3_GM.sf2',
        'C:\\Windows\\System32\\drivers\\config\\FluidR3_GM.sf2',
    ]

    # Also search for any .sf2 files
    search_paths = [
        '/usr/share/sounds',
        '/usr/share/soundfonts',
        '/usr/share/sf2',
        '/Library/Soundfonts',
        os.path.expanduser('~/SoundFonts'),
        os.path.expanduser('~/Soundfonts'),  # Alternative spelling
    ]

    for path in common_paths:
        if os.path.exists(path):
            SOUNDFONT_PATH = path
            return path

    # Search directories
    for base_path in search_paths:
        if os.path.exists(base_path):
            for root, dirs, files in os.walk(base_path):
                for f in files:
                    if f.endswith('.sf2'):
                        SOUNDFONT_PATH = os.path.join(root, f)
                        return SOUNDFONT_PATH

    return None


def check_timidity():
    """Check if timidity is installed."""
    return shutil.which('timidity') is not None


def midi_to_audio(midi_path, audio_path, soundfont_path=None):
    """Convert MIDI file to WAV using timidity."""
    # timidity -Ow = wave output, -o - = stdout
    cmd = [
        'timidity',
        '-Ow',      # Wave output
        '-o', '-',  # Output to stdout
        midi_path
    ]

    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise Exception(f"Timidity error: {result.stderr.decode()}")

    # Write WAV file to stdout
    with open(audio_path, 'wb') as f:
        f.write(result.stdout)

    return audio_path


def midi_to_qrs_wav(midi_path, qrs_path):
    """
    Convert MIDI file to QRS-compatible WAV format.
    QRS Piano CD format: 44.1kHz, 16-bit, mono PCM WAV
    """
    # First convert MIDI to WAV using timidity
    temp_wav = midi_path + '.temp.wav'

    cmd = [
        'timidity',
        '-Ow',
        '-o', '-',
        midi_path
    ]

    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise Exception(f"Timidity error: {result.stderr.decode()}")

    with open(temp_wav, 'wb') as f:
        f.write(result.stdout)

    # Now convert to QRS format using sox (44.1kHz, 16-bit, mono)
    # Check if sox is available
    if shutil.which('sox'):
        sox_cmd = [
            'sox',
            temp_wav,  # input
            '-r', '44100',  # 44.1kHz sample rate
            '-b', '16',     # 16-bit
            '-c', '1',      # mono
            qrs_path        # output
        ]
        sox_result = subprocess.run(sox_cmd, capture_output=True)
        if sox_result.returncode == 0:
            os.remove(temp_wav)
            return qrs_path
        else:
            os.remove(temp_wav)
            raise Exception(f"Sox conversion error: {sox_result.stderr.decode()}")
    else:
        # Fallback: just use the timidity output (usually already 44.1kHz, 16-bit)
        # Rename temp file to qrs_path
        os.rename(temp_wav, qrs_path)
        return qrs_path


def play_audio_file(filepath, stop_event):
    """Play a WAV audio file using afplay (macOS) or aplay (Linux)."""
    import subprocess
    import time

    try:
        # Use system audio player - more reliable than pygame on macOS
        if os.name == 'nt':
            # Windows
            cmd = ['start', '', filepath]
            process = subprocess.Popen(cmd, shell=True)
        elif os.uname().sysname == 'Darwin':
            # macOS - afplay
            process = subprocess.Popen(['afplay', filepath])
        else:
            # Linux - aplay or paplay
            if shutil.which('paplay'):
                process = subprocess.Popen(['paplay', filepath])
            else:
                process = subprocess.Popen(['aplay', filepath])

        # Wait for playback or stop signal
        while process.poll() is None and not stop_event.is_set():
            time.sleep(0.5)

        # If stopped manually, kill the process
        if stop_event.is_set() and process.poll() is None:
            process.kill()

        current_playback['playing'] = False
        current_playback['file_id'] = None
        current_playback['filename'] = None

    except Exception as e:
        print(f"Playback error: {e}")
        current_playback['playing'] = False
        current_playback['file_id'] = None
        current_playback['filename'] = None


@app.route('/')
def index():
    return render_template('index.html')


@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400

    file = request.files['file']

    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not allowed_file(file.filename):
        return jsonify({'error': 'Invalid file type. Only .mid, .midi, and .wav files are allowed'}), 400

    # Keep original filename
    ext = file.filename.rsplit('.', 1)[1].lower()
    original_name = secure_filename(file.filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], original_name)

    # Handle duplicate filenames
    counter = 1
    while os.path.exists(filepath):
        name_without_ext = os.path.splitext(original_name)[0]
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], f"{name_without_ext}_{counter}.{ext}")
        counter += 1

    # Save file
    file.save(filepath)

    # Generate file_id from filename for consistency
    file_id = os.path.splitext(original_name)[0]

    return jsonify({
        'success': True,
        'file_id': file_id,
        'filename': original_name,
        'original_name': file.filename
    })


@app.route('/api/play/<file_id>', methods=['POST'])
def play_file(file_id):
    # Find the uploaded file (try original filename first, then with extensions)
    uploaded_filepath = os.path.join(app.config['UPLOAD_FOLDER'], file_id)

    if not os.path.exists(uploaded_filepath):
        # Try with extensions
        for ext in ['.mid', '.midi', '.wav']:
            test_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{file_id}{ext}")
            if os.path.exists(test_path):
                uploaded_filepath = test_path
                break

    if not os.path.exists(uploaded_filepath):
        return jsonify({'error': 'File not found'}), 404

    # Stop any current playback
    if current_playback['playing']:
        current_playback['stop_event'].set()

    ext = os.path.splitext(uploaded_filepath)[1].lower()

    # For MIDI files, convert to audio first; WAV files play directly
    if ext in ['.mid', '.midi']:
        audio_filename = f"{file_id}.wav"
        audio_filepath = os.path.join(app.config['AUDIO_FOLDER'], audio_filename)

        try:
            midi_to_audio(uploaded_filepath, audio_filepath, SOUNDFONT_PATH)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    else:
        # WAV file - play directly
        audio_filepath = uploaded_filepath

    # Start playback
    current_playback['stop_event'] = threading.Event()
    current_playback['file_id'] = file_id
    current_playback['filename'] = os.path.basename(uploaded_filepath)
    current_playback['playing'] = True

    playback_thread = threading.Thread(
        target=play_audio_file,
        args=(audio_filepath, current_playback['stop_event'])
    )
    playback_thread.daemon = True
    playback_thread.start()

    return jsonify({
        'success': True,
        'message': 'Playback started',
        'file_id': file_id,
        'filename': os.path.basename(uploaded_filepath)
    })


@app.route('/api/stop', methods=['POST'])
def stop_playback():
    if current_playback['playing']:
        current_playback['stop_event'].set()
        pygame.mixer.stop()
        current_playback['playing'] = False
        current_playback['file_id'] = None
        current_playback['filename'] = None

    return jsonify({
        'success': True,
        'message': 'Playback stopped'
    })


@app.route('/api/status')
def get_status():
    return jsonify({
        'playing': current_playback['playing'],
        'file_id': current_playback['file_id'],
        'filename': current_playback['filename']
    })


@app.route('/api/files')
def list_files():
    files = []
    for filename in os.listdir(app.config['UPLOAD_FOLDER']):
        if allowed_file(filename):
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file_id = os.path.splitext(filename)[0]
            files.append({
                'file_id': file_id,
                'filename': filename,
                'ext': os.path.splitext(filename)[1].lower(),
                'size': os.path.getsize(filepath),
                'uploaded': os.path.getmtime(filepath)
            })

    # Sort by upload time (newest first)
    files.sort(key=lambda x: x['uploaded'], reverse=True)
    return jsonify({'files': files})


@app.route('/api/qrs/<file_id>', methods=['POST'])
def convert_to_qrs(file_id):
    """Convert a MIDI file to QRS-compatible WAV format."""
    # Find the MIDI file
    midi_filepath = os.path.join(app.config['UPLOAD_FOLDER'], file_id)

    if not os.path.exists(midi_filepath):
        for ext in ['.mid', '.midi']:
            test_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{file_id}{ext}")
            if os.path.exists(test_path):
                midi_filepath = test_path
                break

    if not os.path.exists(midi_filepath):
        return jsonify({'error': 'MIDI file not found'}), 404

    ext = os.path.splitext(midi_filepath)[1].lower()
    if ext not in ['.mid', '.midi']:
        return jsonify({'error': 'Only MIDI files can be converted to QRS format'}), 400

    # Create QRS filename (same name, .wav extension)
    original_name = os.path.basename(midi_filepath)
    name_without_ext = os.path.splitext(original_name)[0]
    qrs_filename = f"{name_without_ext}.wav"
    qrs_filepath = os.path.join(app.config['QRS_FOLDER'], qrs_filename)

    # Handle duplicate filenames
    counter = 1
    while os.path.exists(qrs_filepath):
        qrs_filename = f"{name_without_ext}_{counter}.wav"
        qrs_filepath = os.path.join(app.config['QRS_FOLDER'], qrs_filename)
        counter += 1

    try:
        midi_to_qrs_wav(midi_filepath, qrs_filepath)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    return jsonify({
        'success': True,
        'message': 'QRS WAV file created',
        'filename': os.path.basename(qrs_filepath),
        'size': os.path.getsize(qrs_filepath)
    })


@app.route('/api/qrs/files')
def list_qrs_files():
    """List all QRS WAV files."""
    files = []
    qrs_folder = app.config['QRS_FOLDER']

    if os.path.exists(qrs_folder):
        for filename in os.listdir(qrs_folder):
            if filename.lower().endswith('.wav'):
                filepath = os.path.join(qrs_folder, filename)
                file_id = os.path.splitext(filename)[0]
                files.append({
                    'file_id': file_id,
                    'filename': filename,
                    'ext': '.wav',
                    'size': os.path.getsize(filepath),
                    'uploaded': os.path.getmtime(filepath)
                })

    # Sort by creation time (newest first)
    files.sort(key=lambda x: x['uploaded'], reverse=True)
    return jsonify({'files': files})


@app.route('/api/qrs/files/<file_id>', methods=['DELETE'])
def delete_qrs_file(file_id):
    """Delete a QRS WAV file."""
    filepath = os.path.join(app.config['QRS_FOLDER'], file_id)

    if not os.path.exists(filepath):
        for ext in ['.wav']:
            test_path = os.path.join(app.config['QRS_FOLDER'], f"{file_id}{ext}")
            if os.path.exists(test_path):
                filepath = test_path
                break

    if not os.path.exists(filepath):
        return jsonify({'error': 'File not found'}), 404

    os.remove(filepath)
    return jsonify({'success': True, 'message': 'QRS file deleted'})


@app.route('/qrs/<filename>')
def serve_qrs_file(filename):
    """Serve QRS WAV file for download."""
    from flask import send_from_directory
    return send_from_directory(app.config['QRS_FOLDER'], filename)


@app.route('/api/files/<file_id>', methods=['DELETE'])
def delete_file(file_id):
    # Find the file with any supported extension
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], file_id)

    if not os.path.exists(filepath):
        for ext in ['.mid', '.midi', '.wav']:
            test_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{file_id}{ext}")
            if os.path.exists(test_path):
                filepath = test_path
                break

    if not os.path.exists(filepath):
        return jsonify({'error': 'File not found'}), 404

    os.remove(filepath)
    return jsonify({'success': True, 'message': 'File deleted'})


@app.route('/api/devices')
def get_devices():
    """Get system audio info."""
    timidity_available = check_timidity()

    return jsonify({
        'audio_output': 'System default (speakers)',
        'timidity_available': timidity_available,
        'note': 'TiMidity++ has built-in instruments - no soundfont required'
    })


@app.route('/api/system-info')
def system_info():
    """Get system setup information."""
    timidity_available = check_timidity()

    return jsonify({
        'timidity_installed': timidity_available,
        'uses_builtin_instruments': True,
        'setup_instructions': get_setup_instructions() if not timidity_available else None
    })


def get_setup_instructions():
    """Get setup instructions based on platform."""
    return {
        'step1': 'Install timidity:',
        'step1_cmd_macos': 'brew install timidity',
        'step1_cmd_linux': 'sudo apt install timidity',
        'step2': 'No soundfont needed - timidity has built-in instruments!'
    }


if __name__ == '__main__':
    print("Starting MIDI Player Web UI...")

    # Check for timidity at startup
    if check_timidity():
        print("TiMidity found - MIDI playback ready with built-in instruments!")
    else:
        print("WARNING: timidity not found!")
        print("Install with: brew install timidity (macOS) or sudo apt install timidity (Linux)")

    print("Access the web interface at: http://localhost:5000")
    app.run(debug=True, host='0.0.0.0', port=5000)
