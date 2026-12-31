<script lang="ts">
	import Plus from '@lucide/svelte/icons/plus';
	import { page } from '$app/state';
	import AddDevice from '../AddDevice.svelte';
	import DeviceTable from '#lib/components/DeviceTable.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { agents } from '#lib/host.svelte.js';

	const agent = $derived(agents.find((agent) => agent.id === page.params.id));

	let isAdding = $state(page.url.searchParams.has('add'));
</script>

{#if agent}
	<div class="mb-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
		<p class="text-sm text-muted-foreground">Devices that can chat with {agent.name}.</p>
		<Button onclick={() => (isAdding = true)}><Plus />Add device</Button>
	</div>
	<DeviceTable agentId={agent.id} />

	<AddDevice {agent} bind:open={isAdding} />
{/if}
