<script lang="ts">
  // A searchable list of choices: type to narrow it, arrows and Enter to choose. Two forms: a field
  // whose list drops down while it has the focus (the toolbars), or `inline`, a field with its list
  // always shown beneath it inside its container, which then holds and scrolls it (a choice card).
  import { pop } from "../../lib/motion.ts";
  type Item = { id: string; label: string; note?: string; img?: string | null };
  let { items, value = null, placeholder, onpick, width = 220, color = "var(--hue-1)", big = false, inline = false }: { items: Item[]; value?: string | null; placeholder: string; onpick: (id: string) => void; width?: number; color?: string; big?: boolean; inline?: boolean } = $props();
  let text = $state(""), opened = $state(false), at = $state(0);
  const open = $derived(inline || opened);
  const uid = `pk-${Math.random().toString(36).slice(2, 8)}`;
  let list = $state<HTMLElement | null>(null);
  // The option chosen with the arrows stays in view in a list that scrolls.
  $effect(() => { if (open && list) (list.children[at] as HTMLElement | undefined)?.scrollIntoView({ block: "nearest" }); });
  // The list opens under the field toward the side with room, so a field near the window's right
  // edge opens its list leftward, and it never reaches past the window.
  let field = $state<HTMLElement | null>(null), toLeft = $state(false);
  const LIST_W = 320;
  function placeList() {
    const b = field?.getBoundingClientRect();
    if (b) toLeft = b.left + Math.max(LIST_W, b.width) > innerWidth - 8 && b.right - LIST_W > 8;
  }
  const current = $derived(items.find((i) => i.id === value)?.label ?? "");
  const hits = $derived.by(() => { const q = text.trim().toLowerCase(); return (q && q !== current.toLowerCase() ? items.filter((i) => i.label.toLowerCase().includes(q)) : items).slice(0, 60); });
  $effect(() => { if (!opened) text = current; });
  function pick(item: Item | undefined) { if (!item) return; opened = false; onpick(item.id); (document.activeElement as HTMLElement)?.blur(); }
  function key(e: KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); at = (at + (e.key === "ArrowDown" ? 1 : hits.length - 1)) % Math.max(1, hits.length); }
    else if (e.key === "Enter") pick(hits[at]);
    // Inline, Escape is left to the card that holds the picker, which closes as a whole.
    else if (e.key === "Escape" && !inline) { opened = false; (e.target as HTMLElement).blur(); }
  }
</script>

<span class="picker" class:big class:inline style:width={inline ? null : `${width}px`} style:--pc={color} bind:this={field}>
  <input type="text" autocomplete="off" spellcheck="false" {placeholder} aria-label={placeholder} bind:value={text}
    role="combobox" aria-expanded={open} aria-controls="{uid}-list" aria-autocomplete="list" aria-activedescendant={open && hits[at] ? `${uid}-${at}` : undefined}
    onfocus={(e) => { placeList(); opened = true; at = 0; (e.target as HTMLInputElement).select(); }} oninput={() => { if (!opened) placeList(); opened = true; at = 0; }}
    onblur={() => setTimeout(() => (opened = false), 120)} onkeydown={key} />
  {#if open}
    <ul transition:pop={{ duration: inline ? 0 : undefined }} role="listbox" id="{uid}-list" class:to-left={toLeft} bind:this={list}>
      {#each hits as item, i (item.id)}
        <li role="option" id="{uid}-{i}" aria-selected={i === at} onpointermove={() => (at = i)} class:on={i === at} onmousedown={(e) => { e.preventDefault(); pick(item); }}>{#if item.img !== undefined}{#if item.img}<img src={item.img} alt="" />{:else}<b class="ini">{item.label[0]}</b>{/if}{/if}<span class="lbl">{item.label}</span>{#if item.note}<small>{item.note}</small>{/if}</li>
      {:else}<li class="none">Nothing found</li>{/each}
    </ul>
  {/if}
</span>

<style>
  /* The prototype's picker: a glass field with a dot in the colour of what it chooses. */
  .picker { position: relative; display: inline-block; max-width: 100%; }
  .picker::before { content: ""; position: absolute; left: 12px; top: 50%; margin-top: -5px; width: 10px; height: 10px; border-radius: 50%; background: var(--pc); z-index: 1; pointer-events: none; }
  .picker.big::before { left: 12px; margin-top: -5px; width: 10px; height: 10px; }
  /* A field like the toolbar's others: a quiet tint, no frame; the colour of what it chooses rings it while typing. */
  input { width: 100%; height: 32px; padding: 0 12px 0 30px; border: 0; border-radius: 10px; background: color-mix(in srgb, var(--ink) 5%, transparent); color: var(--ink); font: inherit; font-size: 13px; font-weight: 500; outline: none; transition: background-color var(--quick); }
  input::placeholder { color: var(--ink-3); font-weight: 400; }
  input:hover { background: color-mix(in srgb, var(--ink) 8%, transparent); }
  .big input { padding-left: 32px; font-size: 13.5px; }
  input:focus { background: var(--surface); box-shadow: 0 0 0 1.5px var(--pc), 0 0 0 5px color-mix(in srgb, var(--pc) 16%, transparent); }
  ul { position: absolute; z-index: 60; left: 0; top: calc(100% + 4px); min-width: 100%; width: max(320px, 100%); max-width: calc(100vw - 16px); max-height: min(340px, 60vh); overflow: auto; overscroll-behavior: contain; margin: 0; padding: 6px; list-style: none; box-sizing: border-box;
    background: var(--surface); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); }
  li { display: flex; gap: 10px; align-items: center; padding: 5px 8px; border-radius: 10px; cursor: pointer; font-size: 13.5px; color: var(--ink); }
  li.on, li:hover { background: var(--soft, var(--surface-2)); }
  li img, li .ini { width: 28px; height: 28px; border-radius: 50%; object-fit: cover; object-position: top; flex: none; }
  li .ini { display: grid; place-items: center; background: var(--pc); color: #fff; font-size: 12px; font-weight: 600; }
  ul.to-left { left: auto; right: 0; transform-origin: top right; }
  li .lbl { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  li small { margin-left: auto; flex: none; color: var(--ink-3); font-family: var(--font-data); font-size: 11px; white-space: nowrap; }
  li.none { color: var(--ink-3); cursor: default; }
  /* Inline: the field and its list fill the card that holds them; the list scrolls in what is left. */
  .picker.inline { display: flex; flex-direction: column; gap: 8px; width: 100%; min-height: 0; flex: 1; }
  .inline input { height: 38px; flex: none; }
  /* The dot belongs to the field, not to the whole column. */
  .picker.inline::before { top: 19px; }
  .inline ul { position: static; width: auto; max-width: none; max-height: none; min-height: 0; flex: 1; padding: 2px; border: 0; border-radius: 0; box-shadow: none; background: none; }
  .inline li { padding: 6px 8px; }
</style>
