<!-- Where a model is, for an agent with a web address. -->
<script lang="ts">
	import PasswordInput from '#lib/components/PasswordInput.svelte';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';

	interface Props {
		url: string;
		model: string;
		key: string;
		/** Whether the server has a key already, which stays if the field is left empty. */
		hasKey?: boolean;
	}

	let { url = $bindable(), model = $bindable(), key = $bindable(), hasKey = false }: Props = $props();

	const id = $props.id();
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
	<Label for="{id}-model" class="font-normal">Model</Label>
	<Input id="{id}-model" required maxlength={200} autocomplete="off" autocapitalize="none" spellcheck={false} bind:value={model} />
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
