<!-- The steps that link a computer. They're done once its connector connects. -->
<script lang="ts">
	import Copy from '@lucide/svelte/icons/copy';
	import { onMount, untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { Button } from '#lib/components/ui/button/index.js';
	import { computers, createComputerCode } from '#lib/host.svelte.js';

	let { onlinked }: { onlinked: () => void } = $props();

	const before = new Set(untrack(() => computers.map((computer) => computer.id)));

	let code = $state('');
	let problem = $state('');
	let isExpired = $state(false);
	let timer: ReturnType<typeof setTimeout>;

	const steps = $derived([
		{ text: 'Link it with this code. It works once, for 10 minutes.', command: `agenteller-connector link ${code}` },
		{ text: 'Start the connector, and leave it running.', command: 'agenteller-connector run' }
	]);

	async function makeCode() {
		try {
			const made = await createComputerCode();
			code = made.code;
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
		onlinked();
	});

	async function copy(command: string) {
		try {
			await navigator.clipboard.writeText(command);
			toast.success('Copied');
		} catch {
			toast.error("It couldn't be copied");
		}
	}
</script>

<div class="grid grid-cols-1 gap-3 rounded-lg border p-3">
	<h3 class="font-medium">Link a computer</h3>
	{#if problem}
		<p class="text-destructive">{problem}</p>
	{:else if isExpired}
		<p>This code has expired.</p>
		<div><Button variant="outline" onclick={makeCode}>Make a new one</Button></div>
	{:else if code}
		<ol class="grid grid-cols-1 list-decimal gap-3 pl-5">
			<li>Install the connector on the computer your agent is on. The README says how.</li>
			{#each steps as { text, command } (text)}
				<li>
					{text}
					<div class="mt-1 flex min-w-0 items-center gap-2">
						<code class="min-w-0 flex-1 truncate rounded-lg bg-muted px-3 py-2 text-xs">{command}</code>
						<Button variant="outline" size="sm" onclick={() => copy(command)}><Copy />Copy</Button>
					</div>
				</li>
			{/each}
		</ol>
		<p class="text-xs text-muted-foreground">Waiting for the computer…</p>
	{/if}
</div>
