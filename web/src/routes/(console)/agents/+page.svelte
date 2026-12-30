<script lang="ts">
	import Plus from '@lucide/svelte/icons/plus';
	import Settings from '@lucide/svelte/icons/settings';
	import AddAgent from './AddAgent.svelte';
	import AgentStatus from '#lib/components/AgentStatus.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import { agents, connectionTitles } from '#lib/host.svelte.js';

	let isAdding = $state(false);
</script>

<PageHeader title="Agents" description="The agents your devices can chat with.">
	<Button onclick={() => (isAdding = true)}><Plus />Add agent</Button>
</PageHeader>

<div class="overflow-hidden rounded-lg border bg-card">
	<Table.Root>
		<Table.Header>
			<Table.Row>
				<Table.Head class="pl-4">Name</Table.Head>
				<Table.Head>Status</Table.Head>
				<Table.Head class="hidden sm:table-cell">Connection</Table.Head>
				<Table.Head><span class="sr-only">Actions</span></Table.Head>
			</Table.Row>
		</Table.Header>
		<Table.Body>
			{#each agents as agent (agent.id)}
				<Table.Row>
					<Table.Cell class="pl-4 font-medium whitespace-normal">{agent.name}</Table.Cell>
					<Table.Cell><AgentStatus state={agent.state} /></Table.Cell>
					<Table.Cell class="hidden text-muted-foreground sm:table-cell">{connectionTitles[agent.connection]}</Table.Cell>
					<Table.Cell class="pr-4 text-right">
						<Button href="/agents/{agent.id}/settings/" variant="outline" size="sm" aria-label="Configure {agent.name}">
							<Settings />Configure
						</Button>
					</Table.Cell>
				</Table.Row>
			{:else}
				<Table.Row>
					<Table.Cell colspan={4} class="py-8 text-center text-muted-foreground">No agents yet</Table.Cell>
				</Table.Row>
			{/each}
		</Table.Body>
	</Table.Root>
</div>

<AddAgent bind:open={isAdding} />
