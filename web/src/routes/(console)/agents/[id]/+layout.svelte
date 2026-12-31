<script lang="ts">
	import { page } from '$app/state';
	import { attempt } from '#lib/attempt.js';
	import AgentStatus from '#lib/components/AgentStatus.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { agents, isRunning, startAgent, stopAgent } from '#lib/host.svelte.js';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	const back = { title: 'Agents', path: '/agents/' };
	const agent = $derived(agents.find((agent) => agent.id === page.params.id));
	const tabs = $derived([
		{ title: 'Overview', path: `/agents/${page.params.id}/` },
		{ title: 'Connected devices', path: `/agents/${page.params.id}/devices/` },
		{ title: 'Logs', path: `/agents/${page.params.id}/logs/` }
	]);
</script>

{#if agent}
	<PageHeader title={agent.name} {back}>
		{#snippet status()}
			<span class="text-sm" aria-live="polite"><AgentStatus state={agent.state} /></span>
		{/snippet}
		{#if isRunning(agent)}
			<Button variant="outline" onclick={() => attempt(stopAgent(agent.id))}>Stop</Button>
		{:else}
			<Button variant="outline" onclick={() => attempt(startAgent(agent.id))}>Start</Button>
		{/if}
	</PageHeader>

	<nav aria-label="Agent" class="-mt-3 mb-6 flex gap-5 border-b text-sm">
		{#each tabs as { title, path } (path)}
			{@render tab(title, path, page.url.pathname === path)}
		{/each}
	</nav>

	{#key agent.id}{@render children()}{/key}
{:else}
	<PageHeader title="Agent not found" description="It may have been removed." {back} />
{/if}

{#snippet tab(title: string, path: string, isCurrent: boolean)}
	<a
		href={path}
		aria-current={isCurrent ? 'page' : undefined}
		class={[
			'-mb-px border-b-2 py-2 outline-none focus-visible:underline',
			isCurrent ? 'border-primary font-medium' : 'border-transparent text-muted-foreground hover:text-foreground'
		]}
	>
		{title}
	</a>
{/snippet}
