<script lang="ts">
	import { attempt } from '#lib/attempt.js';
	import RobotIcon from '#lib/components/RobotIcon.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { shrink } from '#lib/photo.js';
	import { photoOf, removePhoto, setPhoto, type Agent } from '#lib/host.svelte.js';

	let { agent }: { agent: Agent } = $props();

	let picker: HTMLInputElement;
	const photo = $derived(photoOf(agent));

	async function upload() {
		const file = picker.files?.[0];
		picker.value = ''; // so the same file can be picked again
		if (file) await attempt(shrink(file).then((small) => setPhoto(agent.id, small)), 'Photo saved');
	}
</script>

<div class="flex items-center gap-4">
	{#if photo}
		<img src={photo} alt="{agent.name}'s photo" class="size-16 rounded-full object-cover" />
	{:else}
		<div class="grid size-16 place-items-center rounded-full bg-muted text-muted-foreground"><RobotIcon class="size-9" /></div>
	{/if}
	<div>
		<div class="flex gap-2">
			<input bind:this={picker} type="file" accept="image/*" class="hidden" aria-label="Photo" onchange={upload} />
			<Button variant="outline" onclick={() => picker.click()}>{photo ? 'Change photo' : 'Upload photo'}</Button>
			{#if photo}<Button variant="ghost" onclick={() => attempt(removePhoto(agent.id))}>Remove photo</Button>{/if}
		</div>
		<p class="mt-1.5 text-xs text-muted-foreground">Shown on every device, unless a device uses its own picture.</p>
	</div>
</div>
