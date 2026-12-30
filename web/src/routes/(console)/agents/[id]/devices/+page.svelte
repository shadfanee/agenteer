<script lang="ts">
	import { page } from '$app/state';
	import AddDevice from './AddDevice.svelte';
	import PasswordDialog from './PasswordDialog.svelte';
	import { attempt } from '#lib/attempt.js';
	import DeviceTable from '#lib/components/DeviceTable.svelte';
	import StatusDot from '#lib/components/StatusDot.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { agents, server, turnOffPassword } from '#lib/host.svelte.js';

	const agent = $derived(agents.find((agent) => agent.id === page.params.id));

	let isAdding = $state(page.url.searchParams.has('add'));
	let isSettingPassword = $state(false);

	async function turnOff() {
		if (agent) await attempt(turnOffPassword(agent.id), 'Password turned off. Devices already added stay added.');
	}
</script>

{#if agent}
	{#if server.address.startsWith('localhost')}
		<p class="mb-6 rounded-lg border bg-card p-4 text-sm">
			Phones can't reach <span class="font-medium">localhost</span>. First
			<a href="/settings/" class="underline underline-offset-4">set this server's address</a>.
		</p>
	{/if}

	<h2 class="mb-3 font-medium">Ways to connect a device</h2>
	<div class="mb-8 divide-y rounded-lg border bg-card text-sm">
		<section class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 p-4">
			<div class="min-w-0 flex-1 basis-60">
				<h3 class="font-medium">QR code</h3>
				<p class="mt-0.5 text-muted-foreground">Scan it in the app to add {agent.name}. Each code adds one device and lasts 10 minutes.</p>
			</div>
			<Button onclick={() => (isAdding = true)}>Show QR code</Button>
		</section>
		<section class="p-4">
			<div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
				<div class="min-w-0 flex-1 basis-60">
					<h3 class="flex items-center gap-2 font-medium">
						Password
						<span class="flex items-center gap-1.5 text-xs font-normal text-muted-foreground">
							<StatusDot color={agent.hasPassword ? 'green' : 'gray'} />{agent.hasPassword ? 'On' : 'Off'}
						</span>
					</h3>
					<p class="mt-0.5 text-muted-foreground">Enter this agent's address and the password in the app.</p>
				</div>
				<div class="flex gap-2">
					{#if agent.hasPassword}
						<Button variant="outline" onclick={turnOff}>Turn off</Button>
						<Button variant="outline" onclick={() => (isSettingPassword = true)}>Change</Button>
					{:else}
						<Button onclick={() => (isSettingPassword = true)}>Set password</Button>
					{/if}
				</div>
			</div>
			{#if agent.hasPassword}
				<dl class="mt-4 grid gap-x-6 gap-y-1 border-t pt-4 sm:grid-cols-[8rem_1fr] sm:gap-y-2">
					<dt class="text-muted-foreground">Address</dt>
					<dd class="break-all">{agent.address}</dd>
					<dt class="text-muted-foreground">Code</dt>
					<dd>
						<span class="font-mono">{server.code}</span>
						<span class="block text-xs text-muted-foreground">Continue in the app only if it shows this same code.</span>
					</dd>
				</dl>
			{/if}
		</section>
	</div>

	<h2 class="mb-3 font-medium">Devices</h2>
	<DeviceTable agentId={agent.id} />

	<AddDevice {agent} bind:open={isAdding} />
	<PasswordDialog {agent} bind:open={isSettingPassword} />
{/if}
