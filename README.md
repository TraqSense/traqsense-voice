# TraqSense Voice

A small standalone text-to-speech program. It reads one request per line on standard input and
writes 24 kHz mono 16 bit PCM audio on standard output. It has no network access, writes no files,
and has no other function.

It is a separate program from the TraqSense desktop app. The app starts it as its own process and
exchanges only the messages described below. No TraqSense app code is in this repository.

## Licence

GPL-3.0-or-later. See `LICENSE`. This program uses espeak-ng (GPL-3.0-or-later) through
`phonemizer` and `espeakng-loader` to turn text into phonemes, which is why the whole program is
released under the GPL. See `NOTICE` for the third-party components and their licences.

## Run

    python -m venv venv
    venv\Scripts\pip install -r requirements.txt
    venv\Scripts\python voice_helper.py --protocol 1 --model <abs path to kokoro .onnx> --voices <abs dir> --threads 2

`--voices` is a folder holding one `<voice id>.npy` style file per voice (for example
`am_fenrir.npy`), each a float32 array as found inside the Kokoro voices archive. The model and
voice files are not in this repository; they come from the Kokoro-82M release (Apache-2.0).

## Protocol v1

First line written by the program:

    {"type":"ready","protocol":1,"engine":"1.0.0","voices":["am_fenrir"]}

Requests, one JSON object per line, at most 4,096 bytes:

    {"id":17,"op":"speak","text":"Brake a touch later.","voice":"am_fenrir","lang":"en-us","speed":1.2}
    {"id":18,"op":"ping"}

Replies: a JSON header line, then for audio exactly `bytes` raw bytes.

    {"id":17,"ok":true,"rate":24000,"channels":1,"format":"s16le","bytes":81600,"madeMs":352}
    {"id":18,"ok":true}
    {"id":17,"ok":false,"error":"bad_request"}

Errors: `bad_request`, `too_long`, `unknown_voice`, `synth_failed`.

Rules: text is 1 to 400 characters from `A-Z a-z 0-9 space , . : ' ? ! -` only; speed 0.7 to 1.6;
language `en-us` or `en-gb`; audio at most 30 seconds. There is no phoneme, markup, file or
configuration operation. The program exits when standard input closes.

## Build (Windows, one-folder)

    venv\Scripts\pip install -r requirements-build.txt
    venv\Scripts\pyinstaller traqsense-voice.spec

Always build one-folder, never one-file.
