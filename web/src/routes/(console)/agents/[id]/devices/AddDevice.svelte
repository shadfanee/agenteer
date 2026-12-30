<script lang="ts">
	import Copy from '@lucide/svelte/icons/copy';
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { renderSVG } from 'uqr';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Dialog from '#lib/components/ui/dialog/index.js';
	import { createInvite, devices, type Agent } from '#lib/host.svelte.js';

	let { agent, open = $bindable() }: { agent: Agent; open: boolean } = $props();

	const agentId = $derived(agent.id);
	const added = $derived(devices.filter((device) => device.agentId === agentId && device.isOnline));

	let token = $state('');
	let secondsLeft = $state(0);
	let problem = $state('');
	let attempt = $state(0);

	const countdown = $derived(`${Math.floor(secondsLeft / 60)}:${String(secondsLeft % 60).padStart(2, '0')}`);

	// Asks for a new invite each time the dialog opens or the user wants another.
	$effect(() => {
		if (!open) return;
		void attempt;
		const id = agentId;
		let expires = 0;
		token = '';
		problem = '';
		createInvite(id).then(
			(invite) => {
				expires = Date.now() + invite.lifetime * 1000;
				token = invite.token;
				update();
			},
			(error) => (problem = error.message)
		);
		const update = () => (secondsLeft = Math.max(0, Math.ceil((expires - Date.now()) / 1000)));
		const timer = setInterval(update, 1000);
		return () => clearInterval(timer);
	});

	/** The devices from before the dialog opened. */
	let before = new Set<string>();
	$effect(() => {
		if (open) before = new Set(untrack(() => devices.map((device) => device.id)));
	});

	// Closes by itself when a new device has connected.
	$effect(() => {
		const device = open && added.find((device) => !before.has(device.id));
		if (!device) return;
		toast.success(`${device.name} is connected to ${agent.name}`);
		open = false;
	});

	async function copy() {
		try {
			await navigator.clipboard.writeText(token);
			toast.success('Invite copied');
		} catch {
			toast.error("The invite couldn't be copied");
		}
	}
</script>

<Dialog.Root bind:open>
	<Dialog.Content>
		<Dialog.Header>
			<Dialog.Title>Connect a device to {agent.name}</Dialog.Title>
		</Dialog.Header>
		<Dialog.Description>
			In the app, tap New agent and scan this code, or paste the invite. It adds one device.
		</Dialog.Description>
		{#if problem}
			<p class="py-10 text-center text-destructive">{problem}</p>
		{:else if !token}
			<p class="py-10 text-center text-muted-foreground">Making a code…</p>
		{:else if secondsLeft > 0}
			<div role="img" aria-label="QR code with the invite" class="mx-auto w-72 max-w-full overflow-hidden rounded-lg bg-white p-2 [&_svg]:block">
				<!-- Made here from our own server's token, so there is no outside HTML in it. -->
				{@html renderSVG(token)}
			</div>
			<div class="flex min-w-0 items-center gap-2">
				<code class="min-w-0 flex-1 truncate rounded-lg bg-muted px-3 py-2 text-xs">{token}</code>
				<Button variant="outline" onclick={copy}><Copy />Copy</Button>
			</div>
			<p class="text-center text-muted-foreground tabular-nums">Waiting for a device. Expires in {countdown}</p>
		{:else}
			<div class="py-10 text-center">
				<p class="font-medium">This invite has expired</p>
				<Button class="mt-4" onclick={() => attempt++}>Make a new one</Button>
			</div>
		{/if}
	</Dialog.Content>
</Dialog.Root>
