<!-- Where a model is, for an agent with a web address. -->
<script lang="ts">
	import PasswordInput from '#lib/components/PasswordInput.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { findModels } from '#lib/host.svelte.js';

	interface Props {
		url: string;
		model: string;
		key: string;
		/** Whether the server has a key already, which stays if the field is left empty. */
		hasKey?: boolean;
		/** The agent whose saved key can be used. */
		agentId?: string;
	}

	let { url = $bindable(), model = $bindable(), key = $bindable(), hasKey = false, agentId }: Props = $props();

	const id = $props.id();

	let models = $state<string[] | null>(null);
	let problem = $state('');
	let isLooking = $state(false);

	/** Those with the typed text in their name, or all of them once one is chosen. */
	const shown = $derived.by(() => {
		const typed = model.trim().toLowerCase();
		return models?.includes(model.trim()) ? models : (models ?? []).filter((name) => name.toLowerCase().includes(typed));
	});

	// A list from another server, or for another key, would be wrong.
	$effect(() => {
		void [url, key, hasKey];
		models = null;
		problem = '';
	});

	async function look() {
		const [askedUrl, askedKey] = [url, key];
		isLooking = true;
		problem = '';
		try {
			const found = await findModels(url, key || (hasKey ? undefined : ''), agentId);
			if (url !== askedUrl || key !== askedKey) return; // changed while waiting
			models = found;
			if (!found.length) problem = 'The server has no models yet.';
		} catch (error) {
			if (url === askedUrl && key === askedKey) problem = error instanceof Error ? error.message : "That didn't work.";
		} finally {
			isLooking = false;
		}
	}
</script>

<div class="grid gap-1.5">
	<Label for="{id}-url" class="font-normal">Address</Label>
	<Input
		id="{id}-url"
		required
		maxlength={500}
		inputmode="url"
		autocomplete="off"
		autocapitalize="none"
		spellcheck={false}
		placeholder="http://localhost:11434/v1"
		bind:value={url}
		aria-describedby="{id}-url-hint"
	/>
	<p id="{id}-url-hint" class="text-xs text-muted-foreground">
		Any server that follows OpenAI's API. If Agenteller runs in Docker, this computer is called host.docker.internal instead of localhost.
	</p>
</div>
<div class="grid gap-1.5">
	<Label for="{id}-key" class="font-normal">API key</Label>
	<PasswordInput
		id="{id}-key"
		maxlength={1000}
		autocomplete="off"
		placeholder={hasKey ? 'Saved. Type a new one to replace it' : 'Only if the server needs one'}
		bind:value={key}
	/>
</div>
<div class="grid gap-1.5">
	<Label for="{id}-model" class="font-normal">Model</Label>
	<div class="flex gap-2">
		<Input id="{id}-model" required maxlength={200} autocomplete="off" autocapitalize="none" spellcheck={false} bind:value={model} />
		<Button variant="outline" disabled={!url.trim() || isLooking} onclick={look}>{isLooking ? 'Looking…' : 'Show models'}</Button>
	</div>
	{#if shown.length}
		<ul aria-label="Models" class="max-h-40 overflow-y-auto rounded-lg border p-1">
			{#each shown as name (name)}
				<li>
					<button
						type="button"
						aria-pressed={name === model.trim()}
						onclick={() => (model = name)}
						class="w-full rounded-md px-2 py-1 text-left break-all outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset aria-pressed:bg-muted aria-pressed:font-medium"
					>
						{name}
					</button>
				</li>
			{/each}
		</ul>
	{/if}
	<p aria-live="polite" class="text-xs text-muted-foreground empty:hidden">
		{problem || (models?.length && !shown.length ? 'No model in the list has that in its name.' : '')}
	</p>
</div>
