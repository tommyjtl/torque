/* Browser WebRTC audio + caption adapter. No API key or canvas tools here. */
(()=>{
  class Captions{
    constructor(){this.rows={user:[],assistant:[]};this.ids=new Set();this.order=[];this.serial=0;}
    append(who,event){
      if(typeof event.delta!=='string'||event.delta.length>4096)return null;
      if(typeof event.event_id==='string'){
        if(this.ids.has(event.event_id))return null;
        this.ids.add(event.event_id);this.order.push(event.event_id);
        if(this.order.length>256)this.ids.delete(this.order.shift());
      }
      const rows=this.rows[who];const previous=rows[rows.length-1];
      const start=Number.isFinite(event.start_ms)?event.start_ms:previous?.end||0;
      const end=Number.isFinite(event.end_ms)?Math.max(start,event.end_ms):start;
      rows.push({start,end,text:event.delta,order:this.serial++});
      rows.sort((a,b)=>a.start-b.start||a.order-b.order);while(rows.length>80)rows.shift();
      let text='',until=0;
      for(const row of rows){
        // A display grouping only: transcript timing is not an executable turn.
        if(row.start>until+2400)text='';
        text+=row.text;until=Math.max(until,row.end);
      }
      return text;
    }
  }

  class VoiceAdapter{
    constructor(onState){
      this.onState=onState;this.config=window.TORQUE_WEB_CONFIG;
      this.running=false;this.generation=0;this.timers=new Set();this.peer=null;this.channel=null;this.stream=null;
      this.audio=new Audio();this.audio.autoplay=true;this.audio.volume=.8;
      this.level=0;this.outputLevel=0;this.state={phase:'idle',connected:false,userText:'',assistantText:'',error:'',finalized:false};
      this.captions=new Captions();this.started=false;this.ready=false;this.closing=false;this.cancelled=false;
      this.creationPending=false;this.created=false;this.usage=null;this.compactionDisabled=false;
      window.addEventListener('pagehide',()=>{
        if(this.channel?.readyState==='open')this.send({type:'session.close'});
        this.cleanup();this.release(true);
      });
    }
    notify(patch){Object.assign(this.state,patch);this.onState({...this.state});}
    later(fn,ms){const g=this.generation;const timer=setTimeout(()=>{this.timers.delete(timer);if(g===this.generation)fn();},ms);this.timers.add(timer);return timer;}
    send(value){if(this.channel?.readyState!=='open')return false;try{this.channel.send(JSON.stringify(value));return true;}catch{return false;}}
    async start(){
      if(this.running){if(this.audioBlocked)await this.resumeAudio();return;}
      const g=++this.generation;this.running=true;this.started=false;this.ready=false;this.closing=false;this.cancelled=false;
      this.created=false;this.creationPending=false;this.requestId=crypto.randomUUID();this.captions=new Captions();this.usage=null;
      this.stopReason=null;this.audioBlocked=false;this.compactionDisabled=false;
      this.notify({phase:'connecting',connected:false,userText:'',assistantText:'',error:'',finalized:false});
      try{
        if(!navigator.mediaDevices?.getUserMedia||!window.RTCPeerConnection)throw new Error('This browser needs localhost or HTTPS and WebRTC microphone support.');
        const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false});
        if(g!==this.generation){stream.getTracks().forEach(t=>t.stop());return;}
        this.stream=stream;stream.getAudioTracks().forEach(t=>{t.enabled=false;});
        const peer=new RTCPeerConnection();this.peer=peer;
        peer.addEventListener('track',event=>{
          if(g!==this.generation)return;
          const remote=new MediaStream([event.track]);this.audio.srcObject=remote;this.monitorOutput(remote);
          this.audio.play().catch(()=>{if(g===this.generation){this.audioBlocked=true;this.notify({error:'Tap the dots once to enable the speaker.'});}});
        });
        peer.addEventListener('connectionstatechange',()=>{
          if(g===this.generation&&peer.connectionState==='failed')this.finish('error','The voice connection was lost. Tap the dots to reconnect.',false);
        });
        stream.getAudioTracks().forEach(track=>peer.addTrack(track,stream));
        this.monitorInput(stream);
        const channel=peer.createDataChannel('oai-events');this.channel=channel;
        channel.addEventListener('message',event=>{if(g===this.generation)this.receive(event.data);});
        channel.addEventListener('close',()=>{
          if(g===this.generation&&this.running)this.finish('error','Voice disconnected before final usage was confirmed.',false);
        });
        channel.addEventListener('error',()=>{
          if(g===this.generation&&this.running)this.finish('error','The voice event connection failed.',false);
        });
        await peer.setLocalDescription(await peer.createOffer());
        if(g!==this.generation)return;
        await this.gatherIce(peer,g);
        if(g!==this.generation)return;
        this.creationPending=true;
        this.requestAbort=new AbortController();
        const requestTimeout=this.later(()=>this.requestAbort?.abort(),30000);
        const response=await fetch('/api/session',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({request_id:this.requestId,csrf:this.config.csrf,sdp:peer.localDescription.sdp}),signal:this.requestAbort.signal});
        const value=await response.json();
        clearTimeout(requestTimeout);this.timers.delete(requestTimeout);this.requestAbort=null;this.creationPending=false;
        if(g!==this.generation){this.release();return;}
        if(!response.ok)throw new Error(typeof value.error==='string'?value.error:'Could not start GPT-Live 1.');
        if(typeof value.session?.id!=='string'||value.transport?.type!=='webrtc'||typeof value.transport.sdp!=='string')throw new Error('The session answer was invalid.');
        this.created=true;this.sessionId=value.session.id;
        await peer.setRemoteDescription({type:'answer',sdp:value.transport.sdp});
        this.later(()=>{if(!this.started)this.finish('error','GPT-Live did not finish connecting. Tap the dots to retry.',false);},20000);
      }catch(error){
        if(g!==this.generation)return;
        const message=error?.name==='NotAllowedError'?'Microphone access was denied. Allow it in the browser, then tap the dots again.':error?.name==='NotFoundError'?'No browser microphone was found.':
          error?.name==='AbortError'?'Session startup timed out. Tap the dots to retry.':
          typeof error?.message==='string'?error.message:'The voice connection could not start.';
        this.finish(this.cancelled?'idle':'error',this.cancelled?'':message,false);
      }
    }
    gatherIce(peer,g){
      if(peer.iceGatheringState==='complete')return Promise.resolve();
      return new Promise((resolve,reject)=>{
        const timeout=setTimeout(()=>{peer.removeEventListener('icegatheringstatechange',changed);reject(new Error('Microphone connection setup timed out.'));},10000);
        const cancel=()=>{clearTimeout(timeout);peer.removeEventListener('icegatheringstatechange',changed);reject(new Error('Connection setup cancelled.'));};
        this.iceCancel=cancel;
        const done=()=>{if(this.iceCancel===cancel)this.iceCancel=null;};
        function changed(){if(peer.iceGatheringState!=='complete')return;clearTimeout(timeout);peer.removeEventListener('icegatheringstatechange',changed);done();resolve();}
        peer.addEventListener('icegatheringstatechange',changed);changed();
      });
    }
    receive(raw){
      if(typeof raw!=='string'||raw.length>128*1024){this.stop('error');return;}
      let event;try{event=JSON.parse(raw);}catch{this.stop('error');return;}
      if(!event||typeof event!=='object'||typeof event.type!=='string'){this.stop('error');return;}
      switch(event.type){
        case 'session.started':
          if(this.started)return;
          if(event.session?.model&&event.session.model!=='gpt-live-1'){this.stop('error');return;}
          this.started=true;this.notify({connected:true});
          this.later(()=>this.stop('expired'),this.config.seconds*1000);
          if(this.cancelled){this.closeSession();return;}
          this.unmuteId='web-mic-'+crypto.randomUUID();
          this.send({type:'session.input_audio.unmute',event_id:this.unmuteId});
          this.later(()=>{if(!this.ready&&!this.cancelled)this.stop('error');},6000);
          break;
        case 'session.input_audio.unmuted':
          if(event.client_event_id!==this.unmuteId||this.ready||this.cancelled)return;
          this.ready=true;this.stream?.getAudioTracks().forEach(t=>{t.enabled=true;});
          this.notify({phase:'listening',connected:true,error:''});
          this.later(()=>{if(!this.cancelled)this.send({type:'session.commentary.append',event_id:'web-hello-'+crypto.randomUUID(),delegation_id:null,content:this.config.greeting});},200);
          break;
        case 'session.input_transcript.delta':
        case 'session.output_transcript.delta':{
          const who=event.type==='session.input_transcript.delta'?'user':'assistant';
          const text=this.captions.append(who,event);
          if(text!==null)this.notify({[who==='user'?'userText':'assistantText']:text});break;
        }
        case 'session.usage.updated':
          if(Number.isFinite(event.usage?.seconds))this.usage={seconds:event.usage.seconds};break;
        case 'session.delegation.created':
          if(typeof event.delegation?.id==='string')this.send({type:'session.commentary.append',event_id:'no-tools-'+crypto.randomUUID(),
            delegation_id:event.delegation.id,content:'This browser test supports conversation and captions only. No drawing, web search or desktop action was run.'});
          break;
        case 'session.closed':
          if(Number.isFinite(event.usage?.seconds))this.usage={seconds:event.usage.seconds};
          this.finish(this.stopReason==='expired'?'expired':this.stopReason==='error'?'error':'idle',
            this.stopReason==='error'?'The voice session encountered an error. Tap the dots to reconnect.':'',true);break;
        case 'error':{
          const message=String(event.error?.message||'').toLowerCase();
          if(event.error?.code==='missing_scope'&&message.includes('api.responses.write')&&message.includes('history compaction')&&message.includes('session will continue')){
            this.compactionDisabled=true;return;
          }
          this.stop('error');break;
        }
      }
    }
    stop(reason='user'){
      if(!this.running)return;
      this.cancelled=true;this.stopReason=reason;this.stream?.getAudioTracks().forEach(t=>{t.enabled=false;});
      this.notify({phase:'cancelling',error:''});
      if(this.started&&this.channel?.readyState==='open')this.closeSession();
      else if(!this.creationPending&&!this.created)this.finish('idle','',false);
      // If SDP creation is in flight, drain its answer before closing. Do not
      // start/retry a second paid session to hide a startup cancellation.
    }
    closeSession(){
      if(this.closing)return;this.closing=true;
      this.send({type:'session.close'});
      this.later(()=>this.finish('error','Connection released; final session usage was not confirmed.',false),15000);
    }
    finish(phase,error,finalized){
      this.cleanup();this.release();
      this.notify({phase,connected:false,error,finalized,userText:finalized?'':this.state.userText,assistantText:finalized?'':this.state.assistantText});
    }
    cleanup(){
      this.generation++;for(const timer of this.timers)clearTimeout(timer);this.timers.clear();
      this.iceCancel?.();this.iceCancel=null;this.requestAbort?.abort();this.requestAbort=null;
      this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;
      this.channel?.close();this.channel=null;this.peer?.close();this.peer=null;
      this.audio.pause();this.audio.srcObject=null;
      if(this.meterFrame)cancelAnimationFrame(this.meterFrame);
      if(this.audioContext)this.audioContext.close().catch(()=>{});this.audioContext=null;
      this.inputAnalyser=null;this.outputAnalyser=null;
      this.running=false;this.ready=false;this.closing=false;this.creationPending=false;this.level=0;this.outputLevel=0;
    }
    release(beacon=false){
      if(!this.requestId)return;
      const body=JSON.stringify({request_id:this.requestId,csrf:this.config.csrf});
      if(beacon&&navigator.sendBeacon){navigator.sendBeacon('/api/release',new Blob([body],{type:'application/json'}));return;}
      fetch('/api/release',{method:'POST',headers:{'Content-Type':'application/json'},body,keepalive:true}).catch(()=>{});
    }
    async resumeAudio(){
      try{await this.audio.play();await this.audioContext?.resume();this.audioBlocked=false;this.notify({error:''});}
      catch{this.notify({error:'The browser is blocking speaker playback. Check its audio permission.'});}
    }
    monitorInput(stream){
      try{
        const AudioContext=window.AudioContext||window.webkitAudioContext;
        this.audioContext=new AudioContext();this.audioContext.resume().catch(()=>{});
        this.inputAnalyser=this.audioContext.createAnalyser();this.inputAnalyser.fftSize=256;
        this.audioContext.createMediaStreamSource(stream).connect(this.inputAnalyser);
        const input=new Uint8Array(256),output=new Uint8Array(256);
        const rms=(analyser,data)=>{if(!analyser)return 0;analyser.getByteTimeDomainData(data);let sum=0;for(const n of data)sum+=((n-128)/128)**2;return Math.min(1,Math.sqrt(sum/data.length)*8);};
        const update=()=>{if(!this.running)return;this.level=rms(this.inputAnalyser,input);this.outputLevel=rms(this.outputAnalyser,output);this.meterFrame=requestAnimationFrame(update);};update();
      }catch{/* Media tracks still carry audio when the optional meter is unavailable. */}
    }
    monitorOutput(stream){
      try{if(this.audioContext){this.outputAnalyser=this.audioContext.createAnalyser();this.outputAnalyser.fftSize=256;this.audioContext.createMediaStreamSource(stream).connect(this.outputAnalyser);}}catch{}
    }
    metadata(){return {running:this.running,session_started:this.started,finalized:this.state.finalized,usage:this.usage,
      microphone_tracks:this.stream?.getAudioTracks().filter(t=>t.readyState==='live').length||0,compaction_disabled:this.compactionDisabled};}
  }
  window.TorqueVoiceAdapter=VoiceAdapter;
})();
