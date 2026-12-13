/* Synthetic WebRTC checks; every session request is intercepted locally. */
const assert=require('node:assert/strict');
const {chromium}=require(process.env.TORQUE_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.TORQUE_WEB_VOICE_URL||'http://127.0.0.1:8875';
const checks=[];

function fixtures({deny=false,delayMic=false,sessionLimit=null}={}){
  window.__voiceFixture={sent:[],tracks:[],resolveMic:null};
  if(sessionLimit!==null)window.addEventListener('DOMContentLoaded',()=>{window.TORQUE_WEB_CONFIG.seconds=sessionLimit;});
  function microphone(){
    const context=new AudioContext();const dest=context.createMediaStreamDestination();
    window.__voiceFixture.tracks.push(...dest.stream.getAudioTracks());return dest.stream;
  }
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
    if(deny)throw new DOMException('Denied fixture','NotAllowedError');
    if(delayMic)return new Promise(resolve=>{window.__voiceFixture.resolveMic=()=>resolve(microphone());});
    return microphone();
  }});
  class Channel extends EventTarget{
    constructor(){super();this.readyState='open';}
    emit(value){this.dispatchEvent(new MessageEvent('message',{data:JSON.stringify(value)}));}
    send(raw){
      const e=JSON.parse(raw);window.__voiceFixture.sent.push(e.type);
      if(e.type==='session.input_audio.unmute')setTimeout(()=>this.emit({type:'session.input_audio.unmuted',client_event_id:e.event_id}),5);
      if(e.type==='session.commentary.append')setTimeout(()=>{
        this.emit({type:'session.input_transcript.delta',event_id:'u1',delta:'Hello',start_ms:100,end_ms:200});
        this.emit({type:'session.output_transcript.delta',event_id:'o1',delta:'Heeey!',start_ms:150,end_ms:250});
        this.emit({type:'session.input_transcript.delta',event_id:'u2',delta:' there',start_ms:200,end_ms:300});
        this.emit({type:'session.input_transcript.delta',event_id:'u2',delta:' there',start_ms:200,end_ms:300});
      },5);
      if(e.type==='session.close')setTimeout(()=>this.emit({type:'session.closed',reason:'close_requested',usage:{seconds:2}}),15);
    }
    close(){this.readyState='closed';this.dispatchEvent(new Event('close'));}
  }
  class Peer extends EventTarget{
    constructor(){super();this.iceGatheringState='complete';this.connectionState='new';}
    addTrack(){}
    createDataChannel(){this.channel=new Channel();return this.channel;}
    async createOffer(){return {type:'offer',sdp:'v=0\r\nm=audio 9 RTP/AVP 111\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n'};}
    async setLocalDescription(value){this.localDescription=value;}
    async setRemoteDescription(){this.connectionState='connected';setTimeout(()=>this.channel.emit({type:'session.started',session:{model:'gpt-live-1'}}),10);}
    close(){this.connectionState='closed';this.dispatchEvent(new Event('connectionstatechange'));}
  }
  window.RTCPeerConnection=Peer;
}

async function fixturePage(browser,options={}){
  const page=await browser.newPage({viewport:{width:900,height:800},colorScheme:'dark'});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  let calls=0,resolveRequest=null;
  await page.addInitScript(fixtures,options);
  await page.route('**/api/session',async route=>{
    calls++;
    if(options.delaySession)await new Promise(resolve=>{resolveRequest=resolve;});
    if(options.rejectSession)return route.fulfill({status:403,contentType:'application/json',body:JSON.stringify({error:'Fixture session refused.'})});
    await route.fulfill({status:201,contentType:'application/json',body:JSON.stringify({session:{id:'fixture-session'},transport:{type:'webrtc',sdp:'v=0\r\nfixture'}})});
  });
  await page.goto(base);await page.locator('#torque-overlay-preview[data-live="true"]').waitFor();
  return {page,errors,calls:()=>calls,resolve:()=>resolveRequest?.()};
}
async function phase(page,name){await page.locator(`.tp-overlay[data-state="${name}"]`).waitFor({state:'visible',timeout:6000});}
async function hold(page){const b=await page.locator('.tp-ring-button').boundingBox();await page.mouse.move(b.x+b.width/2,b.y+b.height/2);await page.mouse.down();await page.waitForTimeout(1100);await page.mouse.up();}

(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:process.env.TORQUE_CHROME_PATH||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'});
  try{
    {
      const f=await fixturePage(browser);const p=f.page;
      assert.equal(f.calls(),0);assert.equal(await p.locator('.tp-state-select').isVisible(),false);assert.equal(await p.locator('.tp-play').isVisible(),false);checks.push('no session or microphone on load; demo controls hidden');
      await p.locator('.tp-ring-button').click();await phase(p,'listening');
      await p.waitForFunction(()=>document.querySelector('.tp-user-text').textContent==='Hello there');
      assert.equal(await p.locator('.tp-assistant-text').innerText(),'Heeey!');
      assert.equal(f.calls(),1);checks.push('live captions remain independent and deduplicate event IDs');
      assert.equal(await p.evaluate(()=>window.__voiceFixture.sent.filter(t=>t==='session.commentary.append').length),1);checks.push('one greeting after microphone acknowledgement');
      await hold(p);await phase(p,'idle');
      const result=await p.evaluate(()=>({meta:document.getElementById('torque-overlay-preview').voice.metadata(),ended:window.__voiceFixture.tracks.every(t=>t.readyState==='ended')}));
      assert.equal(result.meta.finalized,true);assert.equal(result.meta.microphone_tracks,0);assert.equal(result.ended,true);assert.deepEqual(f.errors,[]);checks.push('hold closes gracefully and releases microphone');await p.close();
    }
    {
      const f=await fixturePage(browser,{deny:true});await f.page.locator('.tp-ring-button').click();await phase(f.page,'error');
      assert.match(await f.page.locator('.tp-live-error').innerText(),/denied/);assert.equal(f.calls(),0);assert.deepEqual(f.errors,[]);checks.push('permission denial never creates a paid session');await f.page.close();
    }
    {
      const f=await fixturePage(browser,{delayMic:true});const p=f.page;await p.locator('.tp-ring-button').click();
      await p.waitForFunction(()=>!!window.__voiceFixture.resolveMic);await hold(p);await phase(p,'idle');
      await p.evaluate(()=>window.__voiceFixture.resolveMic());await p.waitForTimeout(100);
      assert.equal(f.calls(),0);assert.equal(await p.evaluate(()=>window.__voiceFixture.tracks.every(t=>t.readyState==='ended')),true);assert.deepEqual(f.errors,[]);checks.push('cancelling permission startup releases a late microphone');await p.close();
    }
    {
      const f=await fixturePage(browser,{delaySession:true});const p=f.page;await p.locator('.tp-ring-button').click();
      await p.waitForFunction(()=>document.getElementById('torque-overlay-preview').voice.creationPending);await hold(p);f.resolve();await phase(p,'idle');
      assert.equal(f.calls(),1);assert.equal(await p.evaluate(()=>window.__voiceFixture.sent.includes('session.input_audio.unmute')),false);assert.equal(await p.evaluate(()=>document.getElementById('torque-overlay-preview').voice.state.finalized),true);assert.deepEqual(f.errors,[]);checks.push('startup cancellation drains the answer and closes without unmuting');await p.close();
    }
    {
      const f=await fixturePage(browser,{rejectSession:true});const p=f.page;await p.locator('.tp-ring-button').click();await phase(p,'error');await p.waitForTimeout(250);
      assert.equal(f.calls(),1);assert.equal(await p.evaluate(()=>window.__voiceFixture.tracks.every(t=>t.readyState==='ended')),true);assert.deepEqual(f.errors,[]);checks.push('provider refusal does not retry and releases capture');await p.close();
    }
    {
      const f=await fixturePage(browser,{sessionLimit:.05});await f.page.locator('.tp-ring-button').click();await phase(f.page,'expired');
      assert.equal(f.calls(),1);assert.equal(await f.page.evaluate(()=>document.getElementById('torque-overlay-preview').voice.state.finalized),true);assert.deepEqual(f.errors,[]);checks.push('session timer closes through the same finalization path');await f.page.close();
    }
    console.log(JSON.stringify({synthetic_browser_checks:checks,model_calls:0}));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
