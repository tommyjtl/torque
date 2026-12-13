"""Waveform/spectral inspection and nonclipping listening copies of a private WAV."""
import argparse
import hashlib
import json
from pathlib import Path
import wave
import numpy as np
from scipy import signal
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def db(value):
    return float(20*np.log10(max(float(value),1e-15)))


def levels(x):
    return {'peak':float(np.max(np.abs(x))), 'peak_dbfs':db(np.max(np.abs(x))),
            'rms':float(np.sqrt(np.mean(x*x))), 'rms_dbfs':db(np.sqrt(np.mean(x*x))),
            'dc_mean':float(np.mean(x))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('wav',type=Path)
    parser.add_argument('--metadata',type=Path,required=True)
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args()
    original_hash=hashlib.sha256(args.wav.read_bytes()).hexdigest()
    meta=json.loads(args.metadata.read_text())
    if original_hash!=meta['sha256']:raise ValueError('Source recording hash mismatch')
    with wave.open(str(args.wav),'rb') as stream:
        if stream.getnchannels()!=1 or stream.getsampwidth()!=2:raise ValueError('Expected mono S16 WAV')
        rate=stream.getframerate();raw=stream.readframes(stream.getnframes())
    integers=np.frombuffer(raw,dtype='<i2')
    x=integers.astype(np.float64)/32768
    first,last=meta['processing']['first_frame'],meta['processing']['last_frame']
    speech=x[first:last];quiet=x[:round(3*rate)]
    time=np.arange(len(x))/rate
    args.output_dir.mkdir(parents=True,exist_ok=True)
    prefix=args.output_dir/args.wav.stem
    plot=Path(str(prefix)+'-analysis.png');report=Path(str(prefix)+'-analysis.json')
    copies=[Path(str(prefix)+f'-{gain}x.wav') for gain in (2,3)]
    if any(p.exists() for p in [plot,report,*copies]):raise ValueError('Analysis output exists; refusing to overwrite')
    model_input=meta.get('recognizer_input') or {}
    model_gain=model_input.get('linear_gain_before_limiter',meta['processing']['gain'])
    model_peak=model_input.get('peak',meta['processing']['predicted_peak'])
    result={'source_sha256':original_hash,'seconds':len(x)/rate,'sample_rate':rate,
        'full_recording':levels(x),'selected_utterance_window':levels(speech),'quiet_prefix':levels(quiet),
        'window_seconds':[first/rate,last/rate],
        'full_scale_samples':int(np.count_nonzero((integers==32767)|(integers==-32768))),
        'distinct_sample_values':int(len(np.unique(integers))),
        'utterance_to_quiet_rms_db':db(np.sqrt(np.mean(speech*speech))/np.sqrt(np.mean(quiet*quiet))),
        'utterance_to_quiet_note':'Window-energy ratio, not independently annotated speech SNR',
        'recognizer_gain':model_gain,'recognizer_gain_db':db(model_gain),
        'recognizer_gain_is_before_soft_limiter':model_input.get('soft_limiter',False),
        'recognizer_extra_boost':model_input.get('extra_boost',1),
        'recognizer_peak_dbfs':db(model_peak),'copies':[]}
    for gain,destination in zip((2,3),copies):
        amplified=integers.astype(np.int32)*gain
        if amplified.min() < -32768 or amplified.max() > 32767:
            raise ValueError(f'{gain}x would clip; no clipped copy written')
        with wave.open(str(destination),'wb') as out:
            out.setparams((1,2,rate,0,'NONE','not compressed'))
            out.writeframes(amplified.astype('<i2').tobytes())
        with wave.open(str(destination),'rb') as check:
            actual=np.frombuffer(check.readframes(check.getnframes()),dtype='<i2')
        if not np.array_equal(actual.astype(np.int32),amplified):raise ValueError('Amplified WAV verification failed')
        result['copies'].append({'path':str(destination),'gain':gain,'gain_db':db(gain),
                                'peak_dbfs':db(np.max(np.abs(amplified.astype(np.float64)))/32768),
                                'clipped_samples':0})
    freq,speech_psd=signal.welch(speech,rate,nperseg=8192,noverlap=4096,scaling='density')
    _,quiet_psd=signal.welch(quiet,rate,nperseg=8192,noverlap=4096,scaling='density')
    bands={}
    total=float(np.trapezoid(speech_psd,freq))
    for low,high in ((0,80),(80,300),(300,3400),(3400,8000),(8000,24000)):
        mask=(freq>=low)&(freq<high)
        bands[f'{low}-{high}_Hz']=float(np.trapezoid(speech_psd[mask],freq[mask])/total)
    result['utterance_spectral_energy_fractions']=bands
    peaks,_=signal.find_peaks(quiet_psd)
    peaks=[i for i in peaks if 20<=freq[i]<=1000]
    peaks=sorted(peaks,key=lambda i:quiet_psd[i],reverse=True)[:6]
    result['quiet_low_frequency_peaks']=[{'hz':float(freq[i]),'psd_dbfs_per_hz':float(10*np.log10(max(quiet_psd[i],1e-20)))} for i in peaks]
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    fig,axes=plt.subplots(4,1,figsize=(13,13),constrained_layout=True)
    fig.suptitle('UNO Q microphone recording · original capture',fontsize=17,fontweight='bold')
    # Min/max per 2 ms preserves visible transient peaks without plotting 436k points.
    block=96;n=len(x)//block;chunks=x[:n*block].reshape(n,block);times=np.arange(n)*block/rate
    axes[0].fill_between(times,chunks.min(axis=1),chunks.max(axis=1),color='#176b9e',linewidth=.3)
    axes[0].axvspan(0,3,color='#999999',alpha=.14,label='quiet calibration')
    axes[0].axvspan(first/rate,last/rate,color='#19a774',alpha=.10,label='selected utterance window')
    axes[0].set(xlim=(0,len(x)/rate),ylabel='Amplitude / full scale',
        title=f"Waveform — zoomed vertical scale · raw peak {result['full_recording']['peak_dbfs']:.1f} dBFS · no full-scale clipping")
    axes[0].legend(loc='upper right',frameon=False)
    win=round(.02*rate);n=len(x)//win
    envelope=np.sqrt(np.mean(x[:n*win].reshape(n,win)**2,axis=1))
    axes[1].plot((np.arange(n)+.5)*win/rate,20*np.log10(np.maximum(envelope,1e-8)),color='#176b9e')
    axes[1].axhline(result['quiet_prefix']['rms_dbfs'],color='#888888',linestyle='--',label='quiet-prefix RMS')
    axes[1].set(xlim=(0,len(x)/rate),ylim=(-90,-20),ylabel='RMS level (dBFS)',xlabel='Time (seconds)',title='20 ms signal level')
    axes[1].legend(loc='upper right',frameon=False)
    axes[2].semilogx(freq[1:],10*np.log10(np.maximum(speech_psd[1:],1e-20)),label='selected utterance',color='#176b9e')
    axes[2].semilogx(freq[1:],10*np.log10(np.maximum(quiet_psd[1:],1e-20)),label='quiet calibration',color='#999999',alpha=.9)
    axes[2].set(xlim=(20,16000),ylim=(-150,-55),xlabel='Frequency (Hz)',ylabel='Power density (dBFS/Hz)',title='Frequency spectrum · Welch estimate')
    axes[2].grid(alpha=.15,which='both');axes[2].legend(frameon=False)
    f,t,power=signal.spectrogram(x,rate,nperseg=2048,noverlap=1536,scaling='density',mode='psd')
    keep=f<=8000;power_db=10*np.log10(np.maximum(power[keep],1e-20))
    vmax=float(np.percentile(power_db,99.8));vmin=vmax-65
    mesh=axes[3].pcolormesh(t,f[keep]/1000,power_db,shading='auto',cmap='magma',vmin=vmin,vmax=vmax)
    axes[3].set(xlim=(0,len(x)/rate),xlabel='Time (seconds)',ylabel='Frequency (kHz)',title='Spectrogram · same raw amplitude scale across time')
    fig.colorbar(mesh,ax=axes[3],label='dBFS/Hz')
    fig.savefig(plot,dpi=150);plt.close(fig)
    if hashlib.sha256(args.wav.read_bytes()).hexdigest()!=original_hash:raise ValueError('Original changed')
    report.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    print('PLOT: '+str(plot))


if __name__=='__main__':main()
