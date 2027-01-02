<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import AgentForm from '../AgentForm.svelte';
	import AddDevice from './AddDevice.svelte';
	import ConnectionDialog from './ConnectionDialog.svelte';
	import FolderDialog from './FolderDialog.svelte';
	import OpenSettings from './OpenSettings.svelte';
	import PasswordDialog from './PasswordDialog.svelte';
	import Photo from './Photo.svelte';
	import { attempt } from '#lib/attempt.js';
	import Section from '#lib/components/Section.svelte';
	import StatusDot from '#lib/components/StatusDot.svelte';
	import * as AlertDialog from '#lib/components/ui/alert-dialog/index.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import { agents, connectionTitles, removeAgent, renameAgent, server, turnOffPassword } from '#lib/host.svelte.js';

	const id = $derived(page.params.id ?? '');
	const agent = $derived(agents.find((agent) => agent.id === id));

	const isPasswordOn = $derived(agent?.hasPassword && server.allowsPasswords);

	let isAddingDevice = $state(!!page.state.connectsDevice); // right after the agent was added
	let isChangingConnection = $state(false);
	let isChangingFolder = $state(false);
	let isSettingPassword = $state(false);
	let isRemoving = $state(false);

	const turnOff = () => attempt(turnOffPassword(id), 'Password turned off. Devices already added stay added.');

	async function save(name: string) {
		await renameAgent(id, name);
		toast.success('Profile saved');
	}

	async function remove() {
		const removed = id;
		isRemoving = false;
		await goto('/agents/'); // first, so this page doesn't show that the agent is missing
		await attempt(removeAgent(removed));
	}
</script>

{#if agent}
	<Section title="Profile">
		<div class="grid gap-4 rounded-lg border bg-card p-4">
			<Photo {agent} />
			<AgentForm name={agent.name} {save}>
				{#snippet children(isSaving)}
					<dl class="grid gap-x-6 gap-y-1 sm:grid-cols-[6rem_1fr]">
						<dt class="text-muted-foreground">ID</dt>
						<dd class="font-mono text-xs leading-5 break-all">{agent.id}</dd>
					</dl>
					<div class="flex justify-end"><Button type="submit" disabled={isSaving}>Save</Button></div>
				{/snippet}
			</AgentForm>
		</div>
	</Section>

	<Section title="Connection">
		{#if server.address.startsWith('localhost')}
			<p class="mb-3 rounded-lg border bg-card p-4 text-sm">
				Phones can't reach <span class="font-medium">localhost</span>. First
				<a href="/settings/" class="underline underline-offset-4">set this server's address</a>.
			</p>
		{/if}
		<div class="divide-y rounded-lg border bg-card text-sm">
			<dl class="grid gap-x-6 gap-y-1 p-4 sm:grid-cols-[6rem_1fr] sm:gap-y-2">
				<dt class="text-muted-foreground">Address</dt>
				<dd class="break-all">{agent.address}</dd>
				<dt class="text-muted-foreground">Type</dt>
				<dd>{connectionTitles[agent.connection]}</dd>
				{#if agent.program}
					<dt class="text-muted-foreground">Computer</dt>
					<dd class="break-all">{agent.program.computer || 'Removed'}</dd>
				{/if}
			</dl>
			{#if agent.program}
				<div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-4">
					<div class="min-w-0 flex-1 basis-60">
						<h3 class="font-medium">Folder</h3>
						<p class="mt-0.5 break-all text-muted-foreground">{agent.program.folder || 'None yet'}</p>
					</div>
					<Button variant="outline" onclick={() => (isChangingFolder = true)}>Change</Button>
				</div>
			{/if}
			{#if agent.settings}
				<div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-4">
					<div class="min-w-0 flex-1 basis-60">
						<h3 class="font-medium">Model</h3>
						<p class="mt-0.5 break-all text-muted-foreground">
							{agent.settings.model} at {agent.settings.url}, {agent.settings.hasKey ? 'with an API key' : 'without an API key'}
						</p>
					</div>
					<Button variant="outline" onclick={() => (isChangingConnection = true)}>Change</Button>
				</div>
			{/if}
			<div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-4">
				<div class="min-w-0 flex-1 basis-60">
					<h3 class="font-medium">QR code</h3>
					<p class="mt-0.5 text-muted-foreground">Scan it in the app to add {agent.name}. Each code adds one device and lasts 10 minutes.</p>
				</div>
				<Button onclick={() => (isAddingDevice = true)}>Show QR code</Button>
			</div>
			<div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-4">
				<div class="min-w-0 flex-1 basis-60">
					<h3 class="flex items-center gap-2 font-medium">
						Password
						<span class="flex items-center gap-1.5 text-xs font-normal text-muted-foreground">
							<StatusDot color={isPasswordOn ? 'green' : 'gray'} />{isPasswordOn ? 'On' : 'Off'}
						</span>
					</h3>
					<p class="mt-0.5 text-muted-foreground">
						{#if server.allowsPasswords}
							Enter the address above and the password in the app.
						{:else}
							Passwords are turned off for all agents in <a href="/security/" class="underline underline-offset-4">Security</a>.
						{/if}
					</p>
				</div>
				<div class="flex gap-2">
					{#if !server.allowsPasswords}
						<!-- Nothing to do here until they are turned on again. -->
					{:else if agent.hasPassword}
						<Button variant="outline" onclick={turnOff}>Turn off</Button>
						<Button variant="outline" onclick={() => (isSettingPassword = true)}>Change</Button>
					{:else}
						<Button variant="outline" onclick={() => (isSettingPassword = true)}>Set password</Button>
					{/if}
				</div>
			</div>
		</div>
	</Section>

	{#if agent.program}
		<Section title="Staying open"><OpenSettings {agent} program={agent.program} /></Section>
	{/if}

	<div class="flex flex-wrap items-center justify-between gap-4 rounded-lg border bg-card p-4 text-sm">
		<p>Remove this agent from Agenteller</p>
		<Button variant="destructive" onclick={() => (isRemoving = true)}>Remove</Button>
	</div>

	<AddDevice {agent} bind:open={isAddingDevice} />
	<ConnectionDialog {agent} bind:open={isChangingConnection} />
	<FolderDialog {agent} bind:open={isChangingFolder} />
	<PasswordDialog {agent} bind:open={isSettingPassword} />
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
