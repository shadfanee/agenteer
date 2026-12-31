<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import AgentForm from '../../AgentForm.svelte';
	import Photo from './Photo.svelte';
	import { attempt } from '#lib/attempt.js';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { agents, removeAgent, renameAgent } from '#lib/host.svelte.js';

	const id = $derived(page.params.id ?? '');
	const agent = $derived(agents.find((agent) => agent.id === id));

	let isRemoving = $state(false);

	async function save(name: string) {
		await renameAgent(id, name);
		toast.success('Settings saved');
	}

	async function remove() {
		const removed = id;
		isRemoving = false;
		await goto('/agents/'); // first, so this page doesn't show that the agent is missing
		await attempt(removeAgent(removed));
	}
</script>

{#if agent}
	<div class="grid max-w-xl gap-4 rounded-lg border bg-card p-4">
		<Photo {agent} />
		<AgentForm name={agent.name} {save}>
			{#snippet children(isSaving)}
				<dl class="grid gap-x-6 gap-y-1 border-t pt-4 sm:grid-cols-[5rem_1fr] sm:gap-y-2">
					<dt class="text-muted-foreground">Address</dt>
					<dd class="break-all">{agent.address}</dd>
					<dt class="text-muted-foreground">ID</dt>
					<dd class="font-mono text-xs leading-5 break-all">{agent.id}</dd>
				</dl>
				<div class="flex justify-end"><Button type="submit" disabled={isSaving}>Save</Button></div>
			{/snippet}
		</AgentForm>
	</div>

	<div class="mt-6 flex max-w-xl flex-wrap items-center justify-between gap-4 rounded-lg border bg-card p-4 text-sm">
		<p>Remove this agent from Agenteller</p>
		<Button variant="destructive" onclick={() => (isRemoving = true)}>Remove</Button>
	</div>

	<AlertDialog.Root bind:open={isRemoving}>
		<AlertDialog.Content>
			<AlertDialog.Header>
				<AlertDialog.Title>Remove {agent.name}?</AlertDialog.Title>
				<AlertDialog.Description>Its devices and chats are deleted from this server. This can't be undone.</AlertDialog.Description>
			</AlertDialog.Header>
			<AlertDialog.Footer>
				<AlertDialog.Cancel>Cancel</AlertDialog.Cancel>
				<AlertDialog.Action variant="destructive" onclick={remove}>Remove</AlertDialog.Action>
			</AlertDialog.Footer>
		</AlertDialog.Content>
	</AlertDialog.Root>
{/if}
