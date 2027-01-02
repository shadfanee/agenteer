<!-- One line that installs the connector on a computer and links it. It's done once the connector connects. -->
<script lang="ts">
	import Copy from '@lucide/svelte/icons/copy';
	import LoaderCircle from '@lucide/svelte/icons/loader-circle';
	import Monitor from '@lucide/svelte/icons/monitor';
	import Server from '@lucide/svelte/icons/server';
	import { onMount, untrack, type Snippet } from 'svelte';
	import { toast } from 'svelte-sonner';
	import SystemLogo, { type System } from './SystemLogo.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { computers, createComputerCode, server, type ComputerCode } from '#lib/host.svelte.js';

	/** `onlinked` gets the computer's ID. */
	let { onlinked }: { onlinked: (computerId: string) => void } = $props();

	const before = new Set(untrack(() => computers.map((computer) => computer.id)));
	const places = [
		{ value: 'here', title: 'This computer', hint: 'Where Agenteller runs', icon: Monitor },
		{ value: 'elsewhere', title: 'Another computer', hint: 'Such as a laptop or server', icon: Server }
	] as const;
	const systems: { value: System; title: string; steps: string }[] = [
		{ value: 'linux', title: 'Linux', steps: 'Open a terminal, paste it, and press Enter.' },
		{ value: 'mac', title: 'Mac', steps: 'Open the Terminal app, paste it, and press Return.' },
		{ value: 'windows', title: 'Windows 11', steps: 'Open PowerShell from the Start menu, paste it, and press Enter.' }
	];

	let place = $state<'here' | 'elsewhere'>('here');
	let system = $state<System>(/windows/i.test(navigator.userAgent) ? 'windows' : /macintosh/i.test(navigator.userAgent) ? 'mac' : 'linux');
	let made = $state<ComputerCode | null>(null);
	let problem = $state('');
	let isExpired = $state(false);
	let timer: ReturnType<typeof setTimeout>;

	const needsAddress = $derived(place === 'elsewhere' && (!made?.elsewhere || server.address.startsWith('localhost')));
	/** Without a built connector, only linking is left to do here. */
	const line = $derived(made && (made[place]?.[system === 'windows' ? 'windows' : 'unix'] ?? `agenteller-connector link ${made.code}`));

	async function makeCode() {
		problem = '';
		try {
			made = await createComputerCode();
			isExpired = false;
			clearTimeout(timer);
			timer = setTimeout(() => (isExpired = true), made.lifetime * 1000);
		} catch (error) {
			problem = error instanceof Error ? error.message : "That didn't work.";
		}
	}

	onMount(() => {
		makeCode();
		return () => clearTimeout(timer);
	});

	$effect(() => {
		const computer = computers.find((computer) => computer.isOnline && !before.has(computer.id));
		if (!computer) return;
		toast.success(`${computer.name} is linked`);
		onlinked(computer.id);
	});

	async function copy(text: string) {
		try {
			await navigator.clipboard.writeText(text);
			toast.success('Copied');
		} catch {
			toast.error("It couldn't be copied");
		}
	}
</script>

{#snippet tile(name: string, isChosen: boolean, choose: () => void, content: Snippet)}
	<label
		class={[
			'flex cursor-pointer flex-col items-center gap-2 rounded-lg border p-3 text-center has-focus-visible:ring-2 has-focus-visible:ring-ring',
			isChosen ? 'border-primary ring-1 ring-primary' : 'text-muted-foreground hover:bg-muted'
		]}
	>
		<input type="radio" {name} checked={isChosen} onchange={choose} class="sr-only" />
		{@render content()}
	</label>
{/snippet}

<fieldset>
	<legend class="mb-2 font-medium">Where is your agent?</legend>
	<div class="grid grid-cols-2 gap-2">
		{#each places as { value, title, hint, icon: Icon } (value)}
			{#snippet content()}
				<Icon class="size-7" aria-hidden="true" />
				<span>{title}<span class="block text-xs text-muted-foreground">{hint}</span></span>
			{/snippet}
			{@render tile('place', place === value, () => (place = value), content)}
		{/each}
	</div>
</fieldset>
<fieldset>
	<legend class="mb-2 font-medium">Which system does that computer have?</legend>
	<div class="grid grid-cols-3 gap-2">
		{#each systems as { value, title } (value)}
			{#snippet content()}
				<SystemLogo system={value} />
				<span>{title}</span>
			{/snippet}
			{@render tile('system', system === value, () => (system = value), content)}
		{/each}
	</div>
</fieldset>
{#if problem}
	<p class="text-destructive">{problem}</p>
{:else if needsAddress && made}
	<p class="rounded-lg bg-muted p-3">
		Other computers can't find Agenteller yet. First <a href="/settings/" class="underline underline-offset-4">set its address</a>.
	</p>
{:else if isExpired}
	<div class="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-muted p-3">
		<p>This line is too old to use.</p>
		<Button variant="outline" size="sm" onclick={makeCode}>Make a new one</Button>
	</div>
{:else if made && line}
	<div>
		<h3 class="font-medium">Connect that computer</h3>
		<p class="mt-0.5 text-muted-foreground">
			{made[place] ? '' : 'Install the connector there as the README says. Then: '}Copy this line.
			{systems.find((option) => option.value === system)?.steps}
		</p>
		<div class="mt-2 flex min-w-0 items-center gap-2">
			<code class="min-w-0 flex-1 truncate rounded-lg bg-muted px-3 py-2 text-xs">{line}</code>
			<Button onclick={() => copy(line)}><Copy />Copy</Button>
		</div>
		<p class="mt-3 flex items-center gap-2" role="status">
			<LoaderCircle class="size-4 shrink-0 animate-spin motion-reduce:animate-none" aria-hidden="true" />
			Waiting for that computer. This continues by itself.
		</p>
		<details class="mt-3 text-xs text-muted-foreground">
			<summary class="cursor-pointer">What does this line do?</summary>
			<p class="mt-1">
				It installs a small helper, the connector, which opens your agent when you write to it. It runs quietly in the background and
				needs no administrator. If you remove the computer in Agenteller, the connector uninstalls itself. The line works once, for 10
				minutes.
			</p>
		</details>
	</div>
{/if}
