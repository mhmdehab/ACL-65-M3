export default function({parentElement, data, setTriggerValue}) {
  const host = parentElement.querySelector('.composer-root');
  if (host.instance !== data.instance) {host.composerState=null; host.instance=data.instance;}
  const s = host.composerState ||= {a:data.a, b:data.b, mode:data.mode, text:'', open:false, menu:null,
    lastReplyId:data.latest_reply_id, targetTurnId:data.latest_reply_id, follow:!!data.latest_reply_id};
  // A completed answer is a separate scroll event from sending the question.
  // This also survives Streamlit replacing the pending spinner on a rerun.
  if (data.latest_reply_id && data.latest_reply_id !== s.lastReplyId) {
    s.lastReplyId = data.latest_reply_id;
    s.targetTurnId = data.latest_reply_id;
    s.follow = true;
  }
  const models = data.models;
  const workspace = document.querySelector('.st-key-chat_workspace');
  const messages = document.querySelector('.st-key-chat_messages');
  const composer = document.querySelector('.st-key-composer');
  const main = document.querySelector('[data-testid="stMain"]');
  const replies = () => messages?.querySelectorAll('.chat-answer-start') || [];
  let measuredInput, measuredText, measuredWidth;
  const resizeInput = () => {
    const input = host.querySelector('textarea');
    if (!input) return;
    const width = input.getBoundingClientRect().width;
    if (input === measuredInput && input.value === measuredText && width === measuredWidth) return;
    measuredInput = input; measuredText = input.value; measuredWidth = width;
    const lineHeight = parseFloat(getComputedStyle(input).lineHeight);
    const scrollTop = input.scrollTop;
    input.style.height = '0px';
    const height = Math.max(lineHeight, input.scrollHeight);
    input.style.height = `${Math.min(height, lineHeight * 5)}px`;
    input.style.overflowY = height > lineHeight * 5 ? 'auto' : 'hidden';
    input.scrollTop = scrollTop;
  };
  let frame;
  const layout = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      if (!workspace || !messages || !composer || !main) return;
      const bounds = messages.getBoundingClientRect();
      const width = Math.min(760, bounds.width);
      composer.style.setProperty('--composer-left', `${bounds.left + (bounds.width-width)/2}px`);
      composer.style.setProperty('--composer-width', `${width}px`);
      resizeInput();
      const atBottom = main.scrollHeight - main.clientHeight - main.scrollTop < 5;
      const composerHeight = `${composer.offsetHeight}px`;
      const heightChanged = main.style.getPropertyValue('--composer-height') !== composerHeight;
      // Reserve a separate viewport region for the composer. The main page
      // remains the only scroll owner and clips messages above this region.
      main.style.setProperty('--composer-height', composerHeight);
      if (heightChanged && atBottom && !s.follow) main.scrollTop = main.scrollHeight;
      if (s.follow) {
        const answers = replies();
        const marker = s.targetTurnId
          ? Array.from(answers).find(el => el.dataset.turnId === s.targetTurnId)
          : answers.length >= s.targetReply ? answers[answers.length - 1] : null;
        if (marker) {
          const answer = marker.closest('[data-testid="stChatMessage"]');
          // Keep the beginning of the new answer below the app header as it
          // grows, rather than chasing its bottom through a long response.
          main.scrollTop += answer.getBoundingClientRect().top - main.getBoundingClientRect().top - 64;
        } else {
          main.scrollTop = main.scrollHeight;
        }
      }
    });
  };
  const resize = new ResizeObserver(layout);
  [messages, composer, main].filter(Boolean).forEach(el => resize.observe(el));
  const mutations = new MutationObserver(layout);
  if (messages) mutations.observe(messages, {childList:true, subtree:true, characterData:true});
  const stopFollowing = e => {
    s.follow = false;
  };
  const onKey = e => {
    if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End'].includes(e.key)
        && !e.composedPath().some(el => el?.matches?.('textarea,input,[contenteditable="true"]'))) stopFollowing();
  };
  main?.addEventListener('wheel', stopFollowing, {passive:true});
  main?.addEventListener('touchstart', stopFollowing, {passive:true});
  main?.addEventListener('pointerdown', stopFollowing, {passive:true});
  document.addEventListener('keydown', onKey);
  window.addEventListener('resize', layout);
  const name = id => models.find(m => m.id === id).name;
  const draw = (focus) => {
    const empty = !s.text.trim();
    const slots = ['a','b'].map(slot => {
      const other = slot === 'a' ? 'b' : 'a';
      const current = models.find(m => m.id === s[slot]);
      return {letter:slot.toUpperCase(), open:s.menu === slot,
        label:`Model ${slot.toUpperCase()}: ${current.name}`, name:current.name,
        border:s.menu === slot ? '#ff2d2d' : '#3a3c41',
        badgeBg:slot === 'a' ? '#d91a1a' : '#f4f4f5', badgeFg:slot === 'a' ? '#ffffff' : '#1b1c1e',
        chevron:s.menu === slot ? 'M6 15l6-6 6 6' : 'M6 9l6 6 6-6',
        options:models.map(m => ({...m,on:s[slot] === m.id,
          bg:s[slot] === m.id ? '#3a2427' : 'transparent',
          tag:s[slot] === m.id ? 'Selected' : s[other] === m.id ? `Swap with ${other.toUpperCase()}` : ''}))};
    });
    const modes = [{id:'zero_shot',name:'Zero-shot',note:'No examples given'},
      {id:'few_shot',name:'Few-shot',note:'Learns from examples'}].map(p => ({...p,on:s.mode === p.id,
        border:s.mode === p.id ? '#ff2d2d' : '#45474d', bg:s.mode === p.id ? '#3a2427' : '#222326'}));
    host.innerHTML = template({s, slots, modes, empty,
      nameA:name(s.a),nameB:name(s.b),modeName:s.mode === 'zero_shot' ? 'Zero-shot' : 'Few-shot',
      trigBorder:s.open ? '#d91a1a' : '#45474d',trigBg:s.open ? '#d91a1a' : '#202124',
      sendBg:empty ? '#55575d' : '#ff2d2d',sendCursor:empty ? 'default' : 'pointer'});
    host.querySelector('textarea').value = s.text;
    resizeInput();
    layout();
    if (focus) host.querySelector(focus)?.focus();
  };
  const send = () => {
    if (!s.text.trim()) return;
    const submission = {text:s.text,a:s.a,b:s.b,mode:s.mode};
    s.text=''; s.open=false; s.menu=null;
    s.follow=true;
    s.targetTurnId=null;
    s.targetReply=replies().length + 1;
    draw('textarea');
    layout();
    setTriggerValue('submission', submission);
  };
  host.onclick = e => {
    const b = e.target.closest('button');
    if (!b) return;
    let focus;
    if (b.dataset.slot) {s.menu=s.menu === b.dataset.slot ? null : b.dataset.slot; focus=`[data-slot="${b.dataset.slot}"]`;}
    else if (b.dataset.pick) {
      const slot=b.dataset.target, other=slot === 'a' ? 'b' : 'a';
      if (s[other] === b.dataset.pick) s[other]=s[slot];
      s[slot]=b.dataset.pick; s.menu=null; focus=`[data-slot="${slot}"]`;
    } else if (b.dataset.mode) {s.mode=b.dataset.mode; focus=`[data-mode="${s.mode}"]`;}
    else if (b.dataset.action === 'toggle') {s.open=!s.open; s.menu=null; focus=s.open ? '[data-action="swap"]' : '[aria-label="Race setup"]';}
    else if (b.dataset.action === 'close') {s.open=false; s.menu=null; focus='[aria-label="Race setup"]';}
    else if (b.dataset.action === 'swap') {[s.a,s.b]=[s.b,s.a]; focus='[data-action="swap"]';}
    else if (b.dataset.action === 'send') {send(); return;}
    draw(focus);
  };
  host.oninput = e => {
    if (e.target.tagName !== 'TEXTAREA') return;
    s.text=e.target.value;
    resizeInput();
    layout();
    const button=host.querySelector('[aria-label="Send"]'), empty=!s.text.trim();
    button.disabled=empty; button.style.background=empty ? '#55575d' : '#ff2d2d';
    button.style.cursor=empty ? 'default' : 'pointer';
  };
  host.onkeydown = e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.target.tagName === 'TEXTAREA') {e.preventDefault(); send();}
  };
  const escape = e => {
    if (e.key !== 'Escape' || !s.open) return;
    e.preventDefault();
    if (s.menu) {const slot=s.menu; s.menu=null; draw(`[data-slot="${slot}"]`);}
    else {s.open=false; draw('[aria-label="Race setup"]');}
  };
  document.addEventListener('keydown', escape);
  const outside = e => {
    if (!s.open) return;
    const path = e.composedPath();
    if (path.some(el => el?.matches?.('.pop, [data-action="toggle"]'))) return;
    s.open=false; s.menu=null; draw();
  };
  document.addEventListener('pointerdown', outside);
  draw();
  layout();
  return () => {
    cancelAnimationFrame(frame);
    resize.disconnect();
    mutations.disconnect();
    main?.removeEventListener('wheel', stopFollowing);
    main?.removeEventListener('touchstart', stopFollowing);
    main?.removeEventListener('pointerdown', stopFollowing);
    document.removeEventListener('keydown', onKey);
    window.removeEventListener('resize', layout);
    document.removeEventListener('keydown', escape);
    document.removeEventListener('pointerdown', outside);
  };
}
