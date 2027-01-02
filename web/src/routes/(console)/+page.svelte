<script lang="ts">
	import Monitor from '@lucide/svelte/icons/monitor';
	import Plus from '@lucide/svelte/icons/plus';
	import Smartphone from '@lucide/svelte/icons/smartphone';
	import AddAgent from './agents/AddAgent.svelte';
	import AgentStatus from '#lib/components/AgentStatus.svelte';
	import LogList from '#lib/components/LogList.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Section from '#lib/components/Section.svelte';
	import StatusDot from '#lib/components/StatusDot.svelte';
	import { goto } from '$app/navigation';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.js';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import { duration, timeAgo } from '#lib/format.js';
	import { agents, devices, isComputer, logs } from '#lib/host.svelte.js';

	const connected = $derived(devices.filter((device) => device.isOnline));

	let isAddingAgent = $state(false);

	/** Keeps the times on this page current. */
	let now = $state(Date.now());
	$effect(() => {
		const timer = setInterval(() => (now = Date.now()), 1000);
		return () => clearInterval(timer);
	});
</script>

<PageHeader title="Dashboard" description="What's connected and what's happening right now.">
	<!-- The darker button is the one to start with. -->
	<div class="flex flex-wrap gap-2">
		<Button variant={agents.length ? 'outline' : 'default'} onclick={() => (isAddingAgent = true)}><Plus />Add agent</Button>
		<!-- A device is added to one agent, so ask which. -->
		<DropdownMenu.Root>
			<DropdownMenu.Trigger class={buttonVariants({ variant: agents.length ? 'default' : 'outline' })} disabled={agents.length === 0}><Plus />Add device</DropdownMenu.Trigger>
			<DropdownMenu.Content align="end" class="w-52">
				<DropdownMenu.Group>
					<DropdownMenu.GroupHeading>To which agent?</DropdownMenu.GroupHeading>
					{#each agents as agent (agent.id)}
						<DropdownMenu.Item onSelect={() => goto(`/agents/${agent.id}/devices/?add`)}>{agent.name}</DropdownMenu.Item>
					{/each}
				</DropdownMenu.Group>
			</DropdownMenu.Content>
		</DropdownMenu.Root>
	</div>
</PageHeader>

<Section title="Connected devices" link={{ title: `All devices (${devices.length})`, path: '/security/' }}>
	<ul class="divide-y rounded-lg border bg-card text-sm">
		{#each connected as device (device.id)}
			<li class="flex items-center gap-3 px-4 py-2.5">
				{#if isComputer(device)}<Monitor class="size-4 shrink-0" />{:else}<Smartphone class="size-4 shrink-0" />{/if}
				<span>
					<span class="font-medium">{device.name}</span>
					<span class="block text-xs text-muted-foreground">{agents.find((agent) => agent.id === device.agentId)?.name}</span>
				</span>
				<span class="ml-auto flex items-center gap-2 text-muted-foreground">
					<StatusDot color="green" />Connected {timeAgo(device.lastConnected, now)}
				</span>
			</li>
		{:else}
			<li class="px-4 py-8 text-center text-muted-foreground">No devices are connected</li>
		{/each}
	</ul>
</Section>

<Section title="Agents" link={{ title: `All agents (${agents.length})`, path: '/agents/' }}>
	<div class="overflow-hidden rounded-lg border bg-card">
		<Table.Root>
			<Table.Header>
				<Table.Row>
					<Table.Head class="pl-4 sm:w-52">Name</Table.Head>
					<Table.Head class="sm:w-40">Status</Table.Head>
					<Table.Head>Doing now</Table.Head>
				</Table.Row>
			</Table.Header>
			<Table.Body>
				{#each agents as agent (agent.id)}
					<Table.Row>
						<Table.Cell class="pl-4 font-medium whitespace-normal">{agent.name}</Table.Cell>
						<Table.Cell><AgentStatus state={agent.state} /></Table.Cell>
						<Table.Cell class="whitespace-normal">
							{#if agent.reply}
								Replying in “{agent.reply.chat}”
								<span class="block text-xs text-muted-foreground tabular-nums">
									Asked from {agent.reply.device}, {duration(agent.reply.started, now)}
								</span>
							{:else}
								<span class="text-muted-foreground">{agent.state === 'ready' ? 'Waiting for a message' : 'Nothing'}</span>
							{/if}
						</Table.Cell>
					</Table.Row>
				{:else}
					<Table.Row>
						<Table.Cell colspan={3} class="py-8 text-center text-muted-foreground">No agents yet</Table.Cell>
					</Table.Row>
				{/each}
			</Table.Body>
		</Table.Root>
	</div>
</Section>

<Section title="Recent logs" link={{ title: 'All logs', path: '/logs/' }}>
	<LogList entries={logs} showsAgent />
</Section>

<AddAgent bind:open={isAddingAgent} />
