<script lang="ts">
	import Monitor from '@lucide/svelte/icons/monitor';
	import Smartphone from '@lucide/svelte/icons/smartphone';
	import { attempt } from '#lib/attempt.js';
	import StatusDot from '#lib/components/StatusDot.svelte';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import { formatDate, timeAgo } from '#lib/format.js';
	import { agents, devices, isComputer, removeDevice, type Device } from '#lib/host.svelte.js';

	/** Shows one agent's devices, or every agent's if there is no `agentId`. */
	let { agentId }: { agentId?: string } = $props();

	const showsAgent = $derived(agentId === undefined);
	const shown = $derived(devices.filter((device) => showsAgent || device.agentId === agentId));
	const nameOf = (id?: string) => agents.find((agent) => agent.id === id)?.name;

	let isRemoving = $state(false);
	let selected = $state<Device>();

	function askToRemove(device: Device) {
		selected = device;
		isRemoving = true;
	}

	async function remove() {
		isRemoving = false;
		if (selected) await attempt(removeDevice(selected.id));
	}
</script>

<div class="overflow-hidden rounded-lg border bg-card">
	<Table.Root>
		<Table.Header>
			<Table.Row>
				<Table.Head class="pl-4">Name</Table.Head>
				{#if showsAgent}<Table.Head class="hidden sm:table-cell">Agent</Table.Head>{/if}
				<Table.Head>Status</Table.Head>
				<Table.Head class="hidden sm:table-cell">IP address</Table.Head>
				<Table.Head class="hidden sm:table-cell">Added</Table.Head>
				<Table.Head><span class="sr-only">Actions</span></Table.Head>
			</Table.Row>
		</Table.Header>
		<Table.Body>
			{#each shown as device (device.id)}
				<Table.Row>
					<Table.Cell class="pl-4 whitespace-normal">
						<span class="flex items-center gap-3 font-medium">
							{#if isComputer(device)}<Monitor class="size-4 shrink-0" />{:else}<Smartphone class="size-4 shrink-0" />{/if}
							<span>
								{device.name}
								<!-- On a phone there is no room for columns. -->
								{#if showsAgent}<span class="block text-xs font-normal text-muted-foreground sm:hidden">{nameOf(device.agentId)}</span>{/if}
								{#if device.ip}<span class="block text-xs font-normal text-muted-foreground tabular-nums sm:hidden">{device.ip}</span>{/if}
							</span>
						</span>
					</Table.Cell>
					{#if showsAgent}
						<Table.Cell class="hidden whitespace-normal sm:table-cell">
							<a href="/agents/{device.agentId}/devices/" class="underline-offset-4 hover:underline">{nameOf(device.agentId)}</a>
						</Table.Cell>
					{/if}
					<Table.Cell class="whitespace-normal">
						<span class="flex items-center gap-2">
							<StatusDot color={device.isOnline ? 'green' : 'gray'} />
							{device.isOnline ? 'Connected' : `Last connected ${timeAgo(device.lastConnected)}`}
						</span>
					</Table.Cell>
					<Table.Cell class="hidden text-muted-foreground tabular-nums sm:table-cell">{device.ip || 'Unknown'}</Table.Cell>
					<Table.Cell class="hidden text-muted-foreground sm:table-cell">{formatDate(device.added)}</Table.Cell>
					<Table.Cell class="pr-4 text-right">
						<Button variant="destructive" size="sm" onclick={() => askToRemove(device)} aria-label="Remove {device.name} from {nameOf(device.agentId)}">
							Remove
						</Button>
					</Table.Cell>
				</Table.Row>
			{:else}
				<Table.Row>
					<Table.Cell colspan={showsAgent ? 6 : 5} class="py-8 text-center text-muted-foreground">No devices yet</Table.Cell>
				</Table.Row>
			{/each}
		</Table.Body>
	</Table.Root>
</div>

<AlertDialog.Root bind:open={isRemoving}>
	<AlertDialog.Content>
		<AlertDialog.Header>
			<AlertDialog.Title>Remove {selected?.name} from {nameOf(selected?.agentId)}?</AlertDialog.Title>
			<AlertDialog.Description>
				It's disconnected at once and has to be added again to come back. Your chats stay on this computer.
			</AlertDialog.Description>
		</AlertDialog.Header>
		<AlertDialog.Footer>
			<AlertDialog.Cancel>Cancel</AlertDialog.Cancel>
			<AlertDialog.Action variant="destructive" onclick={remove}>Remove</AlertDialog.Action>
		</AlertDialog.Footer>
	</AlertDialog.Content>
</AlertDialog.Root>
