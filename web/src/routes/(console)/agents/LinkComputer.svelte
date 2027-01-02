<!-- One line that installs the connector on a computer and links it. It's done once the connector connects. -->
<script lang="ts">
	import Copy from '@lucide/svelte/icons/copy';
	import { onMount, untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { Button } from '#lib/components/ui/button/index.js';
	import { computers, createComputerCode, server, type ComputerCode } from '#lib/host.svelte.js';

	/** `onlinked` gets the computer's ID. */
	let { onlinked }: { onlinked: (computerId: string) => void } = $props();

	const before = new Set(untrack(() => computers.map((computer) => computer.id)));
	const places = [
		{ value: 'here', title: 'This computer', hint: 'The one Agenteller runs on' },
		{ value: 'elsewhere', title: 'Another computer', hint: 'At home, at work or a server' }
	] as const;
	const systems = [
		{ value: 'unix', title: 'Linux or Mac', hint: 'Paste it into a terminal' },
		{ value: 'windows', title: 'Windows 11', hint: 'Paste it into PowerShell' }
	] as const;

	let place = $state<'here' | 'elsewhere'>('here');
	let system = $state<'unix' | 'windows'>(/windows/i.test(navigator.userAgent) ? 'windows' : 'unix');
	let made = $state<ComputerCode | null>(null);
	let problem = $state('');
	let isExpired = $state(false);
	let timer: ReturnType<typeof setTimeout>;

	const needsAddress = $derived(place === 'elsewhere' && (!made?.elsewhere || server.address.startsWith('localhost')));
	/** Without a built connector, only linking is left to do here. */
	const line = $derived(made && (made[place]?.[system] ?? `agenteller-connector link ${made.code}`));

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

{#snippet choice(name: string, title: string, hint: string, isChosen: boolean, choose: () => void)}
	<label class={['flex cursor-pointer gap-3 rounded-lg border px-3 py-2.5', isChosen && 'border-primary']}>
		<input type="radio" {name} checked={isChosen} onchange={choose} class="mt-0.5 size-4 shrink-0 accent-primary" />
		<span>{title}<span class="block text-xs text-muted-foreground">{hint}</span></span>
	</label>
{/snippet}

<fieldset>
	<legend class="mb-1.5">Where is it?</legend>
	<div class="grid gap-2 sm:grid-cols-2">
		{#each places as { value, title, hint } (value)}
			{@render choice('place', title, hint, place === value, () => (place = value))}
		{/each}
	</div>
</fieldset>
<fieldset>
	<legend class="mb-1.5">Which system does it have?</legend>
	<div class="grid gap-2 sm:grid-cols-2">
		{#each systems as { value, title, hint } (value)}
			{@render choice('system', title, hint, system === value, () => (system = value))}
		{/each}
	</div>
</fieldset>
{#if problem}
	<p class="text-destructive">{problem}</p>
{:else if needsAddress && made}
	<p class="rounded-lg bg-muted p-3">
		Other computers can't find this server yet. First <a href="/settings/" class="underline underline-offset-4">set its address</a>.
	</p>
{:else if isExpired}
	<div class="flex flex-wrap items-center justify-between gap-3 rounded-lg bg-muted p-3">
		<p>This line has expired.</p>
		<Button variant="outline" size="sm" onclick={makeCode}>Make a new one</Button>
	</div>
{:else if made && line}
	<div class="grid grid-cols-1 gap-2">
		<p>{made[place] ? 'Run this line there:' : 'Install the connector there as the README says, and then run this:'}</p>
		<div class="flex min-w-0 items-center gap-2">
			<code class="min-w-0 flex-1 truncate rounded-lg bg-muted px-3 py-2 text-xs">{line}</code>
			<Button variant="outline" size="sm" onclick={() => copy(line)}><Copy />Copy</Button>
		</div>
		<p class="text-xs text-muted-foreground" aria-live="polite">Waiting for the computer… The line works once, for 10 minutes.</p>
		<details class="text-xs text-muted-foreground">
			<summary class="cursor-pointer">What does it do?</summary>
			<ul class="mt-1 grid list-disc gap-1 pl-4">
				<li>Installs the connector for your user, in a folder of its own. It comes from this Agenteller, and needs no administrator.</li>
				<li>Links that computer to Agenteller, and runs the connector in the background, also after a restart.</li>
				<li>The connector calls Agenteller, so no port has to be opened there. It only opens agents from its own list.</li>
				<li><code>agenteller-connector uninstall</code> removes all of it.</li>
			</ul>
		</details>
	</div>
{/if}
