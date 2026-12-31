<script lang="ts">
	import ChevronLeft from '@lucide/svelte/icons/chevron-left';
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import LogList from './LogList.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { agents, loadLogs, logs, type LogKind, type LogPage } from '#lib/host.svelte.js';

	/** Shows one agent's logs, or everything with a filter for the agent if there is no `agentId`. */
	let { agentId }: { agentId?: string } = $props();

	const kinds: { value: LogKind; title: string }[] = [
		{ value: 'agent', title: 'Agent status' },
		{ value: 'device', title: 'Devices' },
		{ value: 'security', title: 'Security' }
	];

	let kind = $state<LogKind | ''>('');
	let chosenAgent = $state('');
	let search = $state('');
	let pageNumber = $state(1);
	let shown = $state.raw<LogPage>();
	let hasFailed = $state(false);

	const isFiltered = $derived(Boolean(kind || chosenAgent || search.trim()));
	const pages = $derived(shown ? Math.max(1, Math.ceil(shown.total / shown.perPage)) : 1);
	const first = $derived(shown ? (pageNumber - 1) * shown.perPage + 1 : 0);
	const newest = $derived(logs[0]?.id);

	// Loads again when a filter or the page changes. New events only move the first page, so others stay put while reading.
	$effect(() => {
		const page = pageNumber;
		const filter = { agentId: agentId ?? chosenAgent, kind: kind || undefined, search: search.trim() };
		if (page === 1) void newest;
		let isOld = false;
		const load = async () => {
			try {
				const loaded = await loadLogs(page, filter);
				if (isOld) return;
				shown = loaded;
				hasFailed = false;
				if (page > pages) pageNumber = pages; // there are fewer now
			} catch {
				if (!isOld) hasFailed = true;
			}
		};
		const timer = setTimeout(load, filter.search ? 200 : 0); // not for every letter typed
		return () => {
			isOld = true;
			clearTimeout(timer);
		};
	});

	const toFirstPage = () => (pageNumber = 1);

	function clear() {
		kind = chosenAgent = search = '';
		toFirstPage();
	}

	const selectClass =
		'h-8 min-w-0 rounded-lg border border-input bg-card px-2 text-base outline-none focus-visible:border-ring focus-visible:ring-1 focus-visible:ring-ring md:text-sm';
</script>

<div class="mb-3 flex flex-wrap items-center gap-2">
	<Input type="search" placeholder="Search logs" aria-label="Search logs" maxlength={200} class="sm:w-64" bind:value={search} oninput={toFirstPage} />
	<select aria-label="Type of event" class={selectClass} bind:value={kind} onchange={toFirstPage}>
		<option value="">All events</option>
		{#each kinds as { value, title } (value)}<option {value}>{title}</option>{/each}
	</select>
	{#if !agentId}
		<select aria-label="Agent" class={[selectClass, 'max-w-48']} bind:value={chosenAgent} onchange={toFirstPage}>
			<option value="">All agents</option>
			{#each agents as agent (agent.id)}<option value={agent.id}>{agent.name}</option>{/each}
		</select>
	{/if}
	{#if isFiltered}<Button variant="ghost" onclick={clear}>Clear filters</Button>{/if}
</div>

{#if hasFailed}
	<p role="alert" class="mb-3 text-sm text-destructive">The logs couldn't be loaded.</p>
{/if}
{#if shown}
	<LogList entries={shown.entries} showsAgent={!agentId} empty={isFiltered ? 'No logs match these filters' : undefined} />

	<div class="mt-3 flex items-center justify-between gap-4 text-sm text-muted-foreground tabular-nums">
		<p aria-live="polite">
			{#if shown.entries.length > 0}{first}–{first + shown.entries.length - 1} of {shown.total}{/if}
		</p>
		{#if pages > 1}
			<nav aria-label="Pages" class="flex items-center gap-2">
				<Button variant="outline" size="icon" aria-label="Newer logs" disabled={pageNumber === 1} onclick={() => pageNumber--}><ChevronLeft /></Button>
				Page {pageNumber} of {pages}
				<Button variant="outline" size="icon" aria-label="Older logs" disabled={pageNumber >= pages} onclick={() => pageNumber++}><ChevronRight /></Button>
			</nav>
		{/if}
	</div>
{/if}
