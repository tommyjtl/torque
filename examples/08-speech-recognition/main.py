"""One local transcription with matching terminal and LED matrix cues."""
import argparse
from contextlib import nullcontext
from pathlib import Path
import select
import signal
import sys
import time
import wave

from _speech_cues import Cues,preview
from _speech_preprocess import prepare,PRESETS
from _speech_runtime import Worker,validate_runtime
from torque.speech.operations import recording,recognized,private_json,save_recording,read_wav


def live(args,root):
    from torque import Board
    from torque.protocol import Connection
    from _speech_capture import Capture
    if not sys.stdin.isatty():raise RuntimeError('Live recording needs an interactive terminal (use ssh -t when connecting remotely)')
    with Connection() as connection:
        state=connection.request('status')
    if state['active'] or state['pending'] or state['maintenance'] or state['device']['owner']:
        raise RuntimeError('Torque is busy; finish the current work before starting this example')
    if not state['device']['ready']:raise RuntimeError('Torque controller is not ready')
    with (nullcontext(None) if args.console_only else Board()) as board:
        cues=Cues(board)
        try:
            cues.show('loading')
            with Worker(root) as worker:
                cues.show('ready','press Enter within 60 seconds to begin; Ctrl-C exits')
                if not select.select([sys.stdin],[],[],60)[0] or sys.stdin.readline()=='':
                    print('No recording started.',flush=True);return 0
                def stop_requested():
                    if select.select([sys.stdin],[],[],0)[0]:
                        if sys.stdin.readline()=='':raise KeyboardInterrupt
                        return True
                    return False
                print('Wait for the opening sweep before speaking. '+
                      ('This recording will be saved privately for replay.' if args.save else 'Audio stays in memory.'),flush=True)
                details={'input_boost':args.input_boost}
                with Capture(seconds=args.seconds+10) as mic:
                    pcm=recording(mic,cues,args.seconds,stop_requested,details)
                reason='Enter pressed' if details['stop_reason']=='enter' else 'speaking time limit reached'
                print(f"Recording finished: {reason} ({details['speaking_seconds']:.2f}-second speaking window).",flush=True)
                saved=save_recording(pcm,details) if args.save else None
                if saved is not None:print('Saved recording: '+str(saved),flush=True)
                try:
                    recognized(pcm,48000,worker,cues,details,input_boost=args.input_boost)
                    details['recognition_completed']=True
                finally:
                    if saved is not None:private_json(saved.parent/'metadata.json',details)
                time.sleep(1)
        except Exception as error:
            try:cues.show('error',str(error))
            except Exception:pass
            raise
    print('Finished; microphone closed and matrix released.',flush=True)
    return 0


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Run one microphone transcription; source default is an offline cue preview')
    parser.add_argument('--check',action='store_true',help='Check installed assets and microphone access without recording')
    parser.add_argument('--replay',type=Path,metavar='WAV',help='Transcribe an existing WAV; no microphone or MCU access')
    parser.add_argument('--runtime-dir',type=Path,default=Path.home()/'torque/projects/zipformer-cpu')
    parser.add_argument('--seconds',type=int,default=20,help='Maximum speaking window, 5..25 seconds; Enter finishes earlier')
    parser.add_argument('--console-only',action='store_true',help='Live terminal cues without MCU matrix ownership')
    parser.add_argument('--save',action='store_true',help='Save this live recording privately for later local replay; default is memory-only')
    parser.add_argument('--input-boost',type=float,default=3.,help='Extra recognizer input boost after normalization, 1..3 (default 3); larger peaks are softly limited')
    args=parser.parse_args(argv)
    if not 5<=args.seconds<=25:parser.error('--seconds must be in 5..25')
    if not 1<=args.input_boost<=3:parser.error('--input-boost must be in 1..3')
    if args.save and (not args.live or args.check or args.replay):parser.error('--save is only for live recording')
    if not (args.live or args.check or args.replay):preview();return 0
    root=validate_runtime(args.runtime_dir)
    if args.check:
        from torque.audio import audio_capabilities
        capabilities=audio_capabilities()
        print('Pinned CPU worker and model assets: ready')
        print('Microphone access: '+('available' if capabilities['available'] else capabilities['reason']))
        print('No microphone, model process or MCU opened.')
        return 0 if capabilities['available'] else 1
    if args.replay:
        pcm,rate=read_wav(args.replay)
        cues=Cues();cues.show('loading')
        with Worker(root) as worker:recognized(pcm,rate,worker,cues,input_boost=args.input_boost)
        return 0
    return live(args,root)


if __name__=='__main__':
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    signal.signal(signal.SIGHUP,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    try:raise SystemExit(main())
    except KeyboardInterrupt:
        print('\nStopped; microphone and speech-worker cleanup requested.',flush=True)
        raise SystemExit(130)
    except (RuntimeError,OSError,ValueError,TimeoutError,wave.Error) as error:
        print('Speech Recognition: '+str(error),file=sys.stderr)
        raise SystemExit(1)
