// The test plugin's UI: a line in its corner of the overlay, and the tool it was
// told about. Written against the host's v1 contract only.
let line = null;
let off = null;

export function mount(host) {
  line = document.createElement('p');
  line.className = 'hello-plugin';
  line.textContent = `Hello from ${host.context().tool}`;
  host.root.append(line);
  off = host.on('tool', (context) => {
    line.textContent = `Hello from ${context.tool}`;
  });
}

export function unmount() {
  off?.();
  line?.remove();
  line = null;
}
