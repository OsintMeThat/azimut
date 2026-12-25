<script>
  /** What each column of a table is: guessed by the server, corrected here. */
  let { table, onchange } = $props();

  const KINDS = [['units', 'One line per unit'], ['ties', 'One line per tie']];
  const roles = $derived(table.columns.map((column) => column.role));
  /** The dates of a column can be read both ways, and nothing in it says which. */
  const asks = $derived(typeof table.day_first === 'boolean');

  /** One role is one column's: given to another, the first is left out. */
  function set(at, role) {
    onchange({ kind: table.kind, roles: roles.map((held, i) => (i === at ? role : held === role ? '' : held)) });
  }
</script>

<div class="told">
  <p>Say what each column is. The first guess comes from its heading and its cells.{#if asks}{' '}The dates here do not say whether the day or the month comes first.{/if}</p>
  <div class="reads">
    <label>Table of<select class="select" value={table.kind} onchange={(event) => onchange({ kind: event.currentTarget.value, roles: null })}>
      {#each KINDS as [id, label] (id)}<option value={id}>{label}</option>{/each}
    </select></label>
    {#if table.tabs?.length > 1}
      <label>Tab<select class="select" value={table.tab} onchange={(event) => onchange({ tab: event.currentTarget.value, roles: null, day_first: null })}>
        {#each table.tabs as tab (tab)}<option value={tab}>{tab}</option>{/each}
      </select></label>
    {/if}
    {#if table.encodings}
      <label title="Change it when letters come out wrong">Letters read as<select class="select" value={table.encoding} onchange={(event) => onchange({ encoding: event.currentTarget.value, roles: null })}>
        {#each table.encodings as one (one.id)}<option value={one.id}>{one.label}</option>{/each}
      </select></label>
    {/if}
    {#if asks}
      <label title="A date with a day past the 12th would have said it">Dates read as<select class="select" value={String(table.day_first)} onchange={(event) => onchange({ day_first: event.currentTarget.value === 'true' })}>
        <option value="true">03/01 = 3 Jan</option>
        <option value="false">03/01 = 1 Mar</option>
      </select></label>
    {/if}
  </div>
  <div class="sheet">
    <table>
      <thead>
        <tr>
          {#each table.columns as column, at (at)}
            <th class:off={!column.role}>
              <span dir="auto">{column.name}</span>
              <select class="select" aria-label="What {column.name} is" value={column.role} onchange={(event) => set(at, event.currentTarget.value)}>
                <option value="">Leave out</option>
                {#each table.roles as role (role.id)}<option value={role.id}>{role.label}</option>{/each}
              </select>
            </th>
          {/each}
        </tr>
      </thead>
      <tbody>
        {#each table.rows as row, i (i)}
          <tr>{#each table.columns as column, at (at)}<td class:off={!column.role} dir="auto">{row[at] ?? ''}</td>{/each}</tr>
        {/each}
      </tbody>
    </table>
  </div>
  {#if table.total > table.rows.length}<p>The first {table.rows.length} of {table.total} lines.</p>{/if}
</div>

<style>
  p {
    margin: 0 0 10px;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .reads {
    display: flex;
    flex-wrap: wrap;
    gap: 8px 18px;
    margin-bottom: 12px;
  }
  .reads label {
    display: flex;
    align-items: center;
    gap: 7px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    white-space: nowrap;
  }
  .sheet {
    margin-bottom: 10px;
    overflow-x: auto;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--fs-xs);
  }
  th {
    min-width: 116px;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border-strong);
    background: var(--bg-2);
    text-align: left;
    vertical-align: top;
  }
  th span {
    display: block;
    margin-bottom: 6px;
    color: var(--text-1);
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  th select {
    width: 100%;
  }
  td {
    max-width: 240px;
    padding: 6px 10px;
    border-bottom: 1px solid var(--border);
    color: var(--text-1);
    line-height: 1.35;
    vertical-align: top;
  }
  tr:last-child td {
    border-bottom: 0;
  }
  .off span,
  td.off {
    color: var(--text-3);
  }
</style>
