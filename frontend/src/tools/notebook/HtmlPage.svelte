<script module>
  /**
   * The app's own lines in the page it shows, never in an exported file: start where
   * the last page was read to, and say where this one is scrolled to. Inline, which
   * the page's own policy allows, and talking only to the window that holds it.
   *
   * The frame made wider or narrower (the pane dragged, the whole screen, a phone's
   * width) keeps the line read at the top of the view where it was, rather than the
   * same number of pixels down a page that wrapped again. The window holding it can
   * send it back to a scroll it read before (`{ azimutScroll }`), kept through the
   * resize still under way.
   */
  export function keptScroll(html, top, { find = false } = {}) {
    const y = Math.max(0, Math.round(Number(top) || 0));
    const script = `<script>(function(){var y=${y};function go(){if(y)window.scrollTo({top:y,behavior:'instant'});}`
      + `if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',go);else go();`
      // the block of the reading across a line near the top of the view (below a bar the page keeps
      // there), never one held still on the screen, and how far into it the line falls
      + `var spot=null,back=null,held=false,s,t;function line(){return Math.min(96,innerHeight/4);}`
      + `function still(n){for(;n&&n!==document.body;n=n.parentElement){var p=getComputedStyle(n).position;if(p==='sticky'||p==='fixed')return true;}return false;}`
      + `function mark(){var all=document.querySelectorAll('h1,h2,h3,h4,h5,h6,p,li,figure,blockquote,pre,tr,dt,dd'),at=line();`
      + `for(var i=0;i<all.length;i++){var r=all[i].getBoundingClientRect();`
      + `if(r.height&&r.bottom>at&&!still(all[i])){spot={n:all[i],top:r.top,into:r.top<at?(at-r.top)/r.height:0};return;}}spot=null;}`
      + `function keep(){if(back!==null){window.scrollTo({top:back,behavior:'instant'});return;}if(!spot||!spot.n.isConnected)return;`
      + `var r=spot.n.getBoundingClientRect();window.scrollBy({top:r.top-(spot.into?line()-spot.into*r.height:spot.top),behavior:'instant'});}`
      + `function hold(){held=true;clearTimeout(s);s=setTimeout(function(){held=false;back=null;mark();},300);}`
      + `addEventListener('load',function(){if(!held)mark();});`
      + `addEventListener('resize',function(){keep();requestAnimationFrame(keep);hold();});`
      + `addEventListener('message',function(e){if(e.source!==parent||!e.data||typeof e.data.azimutScroll!=='number')return;`
      + `back=Math.max(0,e.data.azimutScroll);keep();hold();});`
      // the note's line of the block read at the top, for a reader that opens the text there
      + `function read(){var all=document.querySelectorAll('[data-line]'),at=line();for(var i=0;i<all.length;i++){`
      + `var r=all[i].getBoundingClientRect();if(r.height&&r.bottom>at&&!still(all[i]))return Number(all[i].getAttribute('data-line'));}return -1;}`
      + `addEventListener('scroll',function(){clearTimeout(t);t=setTimeout(function(){if(!held)mark();`
      + `parent.postMessage({azimutPage:Math.round(scrollY),azimutAt:read()},'*');},80);},{passive:true});`
      + `addEventListener('load',function(){parent.postMessage({azimutAt:read()},'*');});`
      // asked to a line of the note: the last block drawn from a line at or before it, at the top
      + `addEventListener('message',function(e){if(e.source!==parent||!e.data||typeof e.data.azimutGoLine!=='number')return;`
      + `var want=e.data.azimutGoLine,all=document.querySelectorAll('[data-line]'),hit=null;`
      + `for(var i=0;i<all.length;i++){var n=Number(all[i].getAttribute('data-line'));if(n<=want&&!still(all[i]))hit=all[i];else if(n>want)break;}`
      + `back=null;held=false;if(hit){window.scrollTo({top:Math.max(0,hit.getBoundingClientRect().top+scrollY-12),behavior:'instant'});}`
      + `else window.scrollTo({top:0,behavior:'instant'});mark();parent.postMessage({azimutPage:Math.round(scrollY),azimutAt:read()},'*');});`
      // Ctrl+F in the page opens the app's search where the app has one (`find`), else stays the browser's
      + (find ? `addEventListener('keydown',function(e){if((e.ctrlKey||e.metaKey)&&!e.altKey&&(e.key==='f'||e.key==='F')){e.preventDefault();`
        + `parent.postMessage({azimutFindOpen:true},'*');}},true);` : '')
      // the app's search: the words through the page's shown text, accents and case aside, each
      // character folded on its own as lib/notes/find.js folds the note; the place asked selected and in view
      + `var fq=null,fh=[];function fold(s){var o='';for(var i=0;i<s.length;i++){var c=s[i],f=c.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();`
      + `o+=f.length===1?f:(c.toLowerCase().length===1?c.toLowerCase():c);}return o;}`
      + `function hunt(q){fh=[];var w=fold(q);if(!w)return;var tw=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT),n;`
      + `while((n=tw.nextNode())&&fh.length<5000){var p=n.parentElement;if(!p||p.closest('script,style,noscript')||!p.getClientRects().length)continue;`
      + `var t=fold(n.data),i=t.indexOf(w);while(i>=0&&fh.length<5000){fh.push([n,i,w.length]);i=t.indexOf(w,i+w.length);}}}`
      + `addEventListener('message',function(e){if(e.source!==parent||!e.data||!e.data.azimutFind)return;var q=String(e.data.azimutFind.q||'').slice(0,200);`
      + `if(q!==fq){fq=q;hunt(q);}var k=Math.round(Number(e.data.azimutFind.index)||0),at=fh.length?((k%fh.length)+fh.length)%fh.length:-1;`
      + `var s=getSelection();if(s)s.removeAllRanges();if(at>=0&&s){var h=fh[at],r=document.createRange();r.setStart(h[0],h[1]);r.setEnd(h[0],h[1]+h[2]);s.addRange(r);`
      + `var b=h[0].parentElement;if(b)b.scrollIntoView({block:'center'});}`
      + `parent.postMessage({azimutFound:{count:fh.length,at:at}},'*');});`
      // a link out opens in its own tab through the app, which gives it no way back to this page:
      // the frame lets no window of its own leave its sandbox
      + `addEventListener('click',function(e){var a=e.target&&e.target.closest?e.target.closest('a[href]'):null;`
      + `if(!a||!/^https?:/i.test(a.href)||a.getAttribute('href').charAt(0)==='#')return;e.preventDefault();`
      + `parent.postMessage({azimutOpen:String(a.href).slice(0,4000)},'*');});`
      // a link to another note of the case is followed in the app, never as an address
      + `addEventListener('click',function(e){var a=e.target&&e.target.closest?e.target.closest('a[href^="#azimut-note="]'):null;`
      + `if(!a)return;e.preventDefault();parent.postMessage({azimutNote:String(a.getAttribute('href')).slice(13,77)},'*');});`
      // a double-click says the note's line the element comes from, and the word it took, as a TeX viewer does
      + `addEventListener('dblclick',function(e){var n=e.target&&e.target.closest?e.target.closest('[data-line]'):null;if(!n)return;`
      + `var w=String(getSelection?getSelection():'').trim().slice(0,80);`
      + `parent.postMessage({azimutLine:Number(n.getAttribute('data-line')),azimutWord:w},'*');});`
      // a right-click opens the app's menu rather than the browser's: what it is on goes up with it
      + `addEventListener('contextmenu',function(e){var t=e.target,n=t&&t.closest?t.closest('[data-line]'):null,`
      + `a=t&&t.closest?t.closest('a[href]'):null,w='';e.preventDefault();`
      + `try{var r=document.caretRangeFromPoint?document.caretRangeFromPoint(e.clientX,e.clientY):null,`
      + `p=!r&&document.caretPositionFromPoint?document.caretPositionFromPoint(e.clientX,e.clientY):null,`
      + `o=r?r.startContainer:p&&p.offsetNode,k=r?r.startOffset:p&&p.offset;`
      + `if(o&&o.nodeType===3){var x=o.data,i=k,j=k,c=/[\\p{L}\\p{N}'’-]/u;while(i>0&&c.test(x[i-1]))i--;`
      + `while(j<x.length&&c.test(x[j]))j++;w=x.slice(i,j);}}catch(_){}`
      + `var s=String(getSelection?getSelection():'').trim();`
      + `parent.postMessage({azimutMenu:{line:n?Number(n.getAttribute('data-line')):-1,word:w.slice(0,80),`
      + `words:(s||(n?n.innerText:'')).slice(0,4000),href:a&&/^https?:/i.test(a.href)?a.href:'',x:e.clientX,y:e.clientY}},'*');});`
      + `})();<\/script>`;
    const text = String(html ?? '');
    const end = text.lastIndexOf('</body>');
    return end < 0 ? `${text}${script}` : `${text.slice(0, end)}${script}${text.slice(end)}`;
  }

  /**
   * A press inside the page lands in the page's own document, so a menu or a panel
   * floating over the app never hears it and stays open. Taking the focus is what
   * the app does see: the frame then tells the app it was pressed, as any part of
   * the app would, and every press-outside rule closes what it should.
   */
  export function pressFrame(frame) {
    const Pointer = typeof PointerEvent === 'function' ? PointerEvent : MouseEvent;
    frame.dispatchEvent(new Pointer('pointerdown', { bubbles: true, cancelable: true, composed: true }));
    frame.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, composed: true }));
  }
</script>

<script>
  /**
   * An HTML page shown as the file reads in a browser, in a frame that can run the
   * page's own script and open its links in a new tab, and reach nothing of the app.
   *
   * Two frames take turns: the one on screen stays while the next is drawn, and the
   * next opens where the reader had scrolled to, so the page does not blink or jump
   * back to its top each time the note changes.
   */
  import { onDestroy, untrack } from 'svelte';

  let {
    html = '', label = 'The HTML page', online = null, onmenu = null, onat = null, onnote = null, onshown = null, onfind = null, onfound = null,
  } = $props();

  // each frame's page and the `blob:` address it is read from: Chrome draws nothing of a
  // `srcdoc` past about 2 MB, which a note with its pictures reaches
  let frames = $state([{ doc: '', url: '', ticket: 0 }, { doc: '', url: '', ticket: 0 }]);
  let shown = $state(0);
  let ticket = 0;
  let top = 0;
  const elements = $state([]);

  // what each frame has finished loading: a page asked again as the hidden frame holds it
  // (an Undo back to it) loads nothing new there, so it is shown as it stands
  const done = ['', ''];

  $effect(() => {
    const next = html;
    if (!next) return;
    untrack(() => {
      ticket += 1;
      const other = 1 - shown;
      const doc = keptScroll(next, top, { find: Boolean(onfind) });
      const was = frames[other];
      // the same page the hidden frame holds keeps its address, so it does not load again
      const url = was.doc === doc && was.url ? was.url : URL.createObjectURL(new Blob([doc], { type: 'text/html;charset=utf-8' }));
      frames[other] = { doc, url, ticket };
      if (was.url && was.url !== url) URL.revokeObjectURL(was.url);
      if (done[other] === doc) { shown = other; onshown?.(); }
    });
  });

  /** The line asked for before the page was there, sent once it is. */
  let wanted = null;

  function loaded(index) {
    done[index] = frames[index].doc;
    if (!frames[index].doc || frames[index].ticket !== ticket) return;
    shown = index;
    onshown?.();
    if (wanted !== null) goLine(wanted);
  }

  /** Find the words in the page shown and show the place `index` of them (counted round); `onfound` hears how many and which. */
  export function find(words, { index = 0 } = {}) {
    elements[shown]?.contentWindow?.postMessage({ azimutFind: { q: String(words ?? '').slice(0, 200), index } }, '*');
  }

  /** The page shown read from the block drawn from this line of the note (or the last one before it). */
  export function goLine(line) {
    const at = Math.max(0, Math.round(Number(line) || 0));
    const frame = elements[shown];
    if (!frame?.contentWindow || done[shown] !== frames[shown].doc || !frames[shown].doc) { wanted = at; return; }
    wanted = null;
    frame.contentWindow.postMessage({ azimutGoLine: at }, '*');
  }

  /** How far down the page shown is read, in pixels. */
  export function readTo() {
    return top;
  }

  /** The page shown read from `y` again, and the next one drawn opening there too. */
  export function backTo(y) {
    top = Math.max(0, Number(y) || 0);
    elements[shown]?.contentWindow?.postMessage({ azimutScroll: top }, '*');
  }

  function heard(event) {
    if (!elements.some((element) => element?.contentWindow && element.contentWindow === event.source)) return;
    if (event.source !== elements[shown]?.contentWindow) return;
    const asked = event.data?.azimutMenu;
    if (asked && typeof asked === 'object') {
      // where the pointer is in the window: the frame's own place, and its scale when it is drawn smaller
      const frame = elements[shown];
      const box = frame.getBoundingClientRect();
      const scale = frame.offsetWidth ? box.width / frame.offsetWidth : 1;
      const line = Number(asked.line);
      onmenu?.({
        line: Number.isInteger(line) && line >= 0 ? line : -1,
        word: typeof asked.word === 'string' ? asked.word.slice(0, 80) : '',
        words: typeof asked.words === 'string' ? asked.words.slice(0, 4000) : '',
        href: typeof asked.href === 'string' && /^https?:\/\//i.test(asked.href) ? asked.href : '',
        at: { x: box.left + (Number(asked.x) || 0) * scale, y: box.top + (Number(asked.y) || 0) * scale },
      });
      return;
    }
    const line = Number(event.data?.azimutLine);
    if (Number.isInteger(line) && line >= 0) {
      online?.(line, typeof event.data.azimutWord === 'string' ? event.data.azimutWord.slice(0, 80) : '');
      return;
    }
    if (event.data?.azimutFindOpen === true) { onfind?.(); return; }
    const found = event.data?.azimutFound;
    if (found && typeof found === 'object') {
      const count = Math.max(0, Math.min(5000, Number(found.count) || 0));
      const at = Number.isInteger(found.at) && found.at < count ? found.at : -1;
      onfound?.(count, at);
      return;
    }
    // a link out, opened here with no way back to the page or the app
    if (typeof event.data?.azimutOpen === 'string') {
      if (/^https?:\/\//i.test(event.data.azimutOpen)) window.open(event.data.azimutOpen, '_blank', 'noopener,noreferrer');
      return;
    }
    if (typeof event.data?.azimutNote === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(event.data.azimutNote)) {
      onnote?.(event.data.azimutNote);
      return;
    }
    const y = Number(event.data?.azimutPage);
    if (Number.isFinite(y) && y >= 0) top = y;
    const at = Number(event.data?.azimutAt);
    if (Number.isInteger(at)) onat?.(at);
  }
  // The window loses the focus to a frame of this page: read once it has moved.
  let focusCheck = 0;
  function left() {
    clearTimeout(focusCheck);
    focusCheck = setTimeout(() => {
      const frame = document.activeElement;
      if (frame && elements.includes(frame)) pressFrame(frame);
    }, 0);
  }
  window.addEventListener('message', heard);
  window.addEventListener('blur', left);
  onDestroy(() => {
    clearTimeout(focusCheck);
    window.removeEventListener('message', heard);
    window.removeEventListener('blur', left);
    for (const frame of frames) if (frame.url) URL.revokeObjectURL(frame.url);
  });
</script>

<div class="html-page">
  {#each frames as frame, index (index)}
    <iframe bind:this={elements[index]} class:shown={shown === index} title={label} aria-hidden={shown !== index}
      inert={shown !== index} sandbox="allow-scripts allow-popups" referrerpolicy="no-referrer"
      src={frame.url || undefined} onload={() => loaded(index)}></iframe>
  {/each}
</div>

<style>
  .html-page { position: relative; flex: 1; min-height: 0; background: #fff; }
  iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: none; background: #fff; visibility: hidden; }
  iframe.shown { visibility: visible; }
</style>
