<script lang="ts">
	import { attempt } from '#lib/attempt.js';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import { Label } from '#lib/components/ui/label/index.js';
	import { server, setAddress } from '#lib/host.svelte.js';

	let address = $state(server.address);

	function save(event: SubmitEvent) {
		event.preventDefault();
		attempt(setAddress(address.trim()), 'Address saved');
	}
</script>

<PageHeader title="Settings" description="How this server is reached." />

<form onsubmit={save} class="grid max-w-xl gap-4 rounded-lg border bg-card p-4 text-sm">
	<div class="grid gap-1.5">
		<Label for="address" class="font-normal">Server address</Label>
		<Input
			id="address"
			required
			spellcheck={false}
			autocomplete="off"
			pattern={'[A-Za-z0-9.\\-]+:[0-9]{1,5}'}
			title="A name or IP address, a colon and the port, such as home.example.net:8443"
			bind:value={address}
			aria-describedby="address-help"
		/>
		<p id="address-help" class="text-xs text-muted-foreground">
			What phones use to reach this computer, with the port for devices. New QR codes use it. Connected devices are told at
			once, others have to scan a new code.
		</p>
	</div>
	<p class="text-muted-foreground">The web console is on port {server.port}.</p>
	<div class="flex justify-end"><Button type="submit">Save</Button></div>
</form>
