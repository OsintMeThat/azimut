// happy-dom fires `selectionchange` from inside every Selection.collapse(), so
// CodeMirror's DOM observer hears its own selection write in the middle of an update
// and throws "Calls to EditorView.update are not allowed while an update is in
// progress". Queued instead, the writes it answers with fire it again without end.
// Only CodeMirror listens for it and no test moves the selection by it, so the tests
// go without it.
if (typeof window !== 'undefined' && window.happyDOM) {
  const dispatch = document.dispatchEvent.bind(document);
  document.dispatchEvent = (event) => event.type === 'selectionchange' || dispatch(event);
}
