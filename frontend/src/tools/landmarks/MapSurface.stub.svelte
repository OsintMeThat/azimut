<script module>
  /**
   * What a test hands the stub and reads back: the engine it binds, and the map's click and rest as
   * the surface would send them.
   */
  export const stubMap = {
    engine: null,
    click: (/** @type {{ lat: number, lon: number }} */ _point) => {},
    settle: (/** @type {{ lat: number, lon: number, zoom: number, bearing?: number }} */ _camera) => {},
  };
</script>

<script>
  /** Stands in for MapSurface in Landmarks' tests: no WebGL, the engine the test made, the click and the rest. */
  let {
    engine = $bindable(null),
    element = $bindable(null),
    ready = $bindable(false),
    providerId = $bindable(''),
    view = $bindable(null),
    bearing = $bindable(0),
    refused = $bindable(false),
    armed = null,
    overlays = [],
    onclick = () => {},
    onviewsettled = () => {},
    children,
  } = $props();

  let box = $state(null);
  $effect(() => {
    stubMap.click = (point) => onclick(point);
    stubMap.settle = (camera) => onviewsettled(camera);
    element = box;
    engine = stubMap.engine;
    ready = true;
  });
</script>

<div class="stub" bind:this={box} data-armed={String(armed)} data-provider={providerId} data-refused={String(refused)} data-view={JSON.stringify(view)} data-bearing={bearing} data-overlays={JSON.stringify(overlays)}>
  {@render children?.()}
</div>
