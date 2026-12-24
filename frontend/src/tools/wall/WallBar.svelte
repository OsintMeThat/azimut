<script>
  /** The wall's own bar: its name, its reading, find or add, undo, what is shown, share. */
  let { wall, canvas = null, onshare, onpicture } = $props();
</script>
<h2>{wall.state.title}</h2>
