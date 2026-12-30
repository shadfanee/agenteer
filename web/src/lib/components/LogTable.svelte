<script lang="ts">
	import * as Table from '#lib/components/ui/table/index.js';
	import { agents, type LogEntry } from '#lib/host.svelte.js';

	let { entries, showsAgent = false }: { entries: LogEntry[]; showsAgent?: boolean } = $props();

	const dateFormat = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'medium' });
</script>

<div class="overflow-hidden rounded-lg border bg-card">
	<Table.Root>
		<Table.Header>
			<Table.Row>
				<Table.Head class="w-36 pl-4 sm:w-56">Time</Table.Head>
				{#if showsAgent}<Table.Head class="w-28 sm:w-44">Agent</Table.Head>{/if}
				<Table.Head>Event</Table.Head>
			</Table.Row>
		</Table.Header>
		<Table.Body>
			{#each entries as { id, date, text, agentId } (id)}
				<Table.Row>
					<Table.Cell class="pl-4 whitespace-normal text-muted-foreground tabular-nums">{dateFormat.format(date)}</Table.Cell>
					{#if showsAgent}
						{@render agentCell(agentId)}
					{/if}
					<Table.Cell class="whitespace-normal">{text}</Table.Cell>
				</Table.Row>
			{:else}
				<Table.Row>
					<Table.Cell colspan={showsAgent ? 3 : 2} class="py-8 text-center text-muted-foreground">Nothing has happened yet</Table.Cell>
				</Table.Row>
			{/each}
		</Table.Body>
	</Table.Root>
</div>

{#snippet agentCell(agentId: string | null)}
	<Table.Cell class="whitespace-normal">
		{#each agents.filter((agent) => agent.id === agentId) as agent (agent.id)}
			<a href="/agents/{agent.id}/" class="underline-offset-4 hover:underline">{agent.name}</a>
		{/each}
	</Table.Cell>
{/snippet}
