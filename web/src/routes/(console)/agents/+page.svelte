<script lang="ts">
	import Plus from '@lucide/svelte/icons/plus';
	import Settings from '@lucide/svelte/icons/settings';
	import AddAgent from './AddAgent.svelte';
	import AgentStatus from '#lib/components/AgentStatus.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import Section from '#lib/components/Section.svelte';
	import StatusDot from '#lib/components/StatusDot.svelte';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import { attempt } from '#lib/attempt.js';
	import { agents, computers, connectionTitles, removeComputer, type Computer } from '#lib/host.svelte.js';

	let isAdding = $state(false);
	let removing = $state<Computer | null>(null);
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
						<Button href="/agents/{agent.id}/" variant="outline" size="sm" aria-label="Configure {agent.name}">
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

{#if computers.length}
	<div class="mt-8">
		<Section title="Computers">
			<ul class="divide-y rounded-lg border bg-card text-sm">
				{#each computers as computer (computer.id)}
					<li class="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 p-4">
						<div class="min-w-0">
							<p class="font-medium break-all">{computer.name}</p>
							<p class="mt-0.5 flex items-center gap-1.5 text-muted-foreground">
								<StatusDot color={computer.isOnline ? 'green' : 'gray'} />
								{computer.isOnline ? 'Connected' : `Last connected ${computer.lastConnected.toLocaleString()}`}
							</p>
						</div>
						<Button variant="outline" size="sm" aria-label="Remove {computer.name}" onclick={() => (removing = computer)}>Remove</Button>
					</li>
				{/each}
			</ul>
		</Section>
	</div>
{/if}

<AlertDialog.Root bind:open={() => !!removing, (open) => !open && (removing = null)}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Remove {removing?.name}?</AlertDialog.Title>
			<AlertDialog.Description>
				The connector uninstalls itself from it{removing?.isOnline ? '' : ' the next time it connects'}. Your agents there, such as Claude
				Code, and your projects aren't touched. In Agenteller, its agents stop working, and their chats are kept.
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Cancel</AlertDialog.Cancel>
			<AlertDialog.Action
				variant="destructive"
				onclick={() => {
					if (removing) attempt(removeComputer(removing.id), 'Computer removed');
					removing = null;
				}}>Remove</AlertDialog.Action
			>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>

<AddAgent bind:open={isAdding} />
