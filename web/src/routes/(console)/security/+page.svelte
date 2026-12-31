<script lang="ts">
	import { attempt } from '#lib/attempt.js';
	import DeviceTable from '#lib/components/DeviceTable.svelte';
	import PageHeader from '#lib/components/PageHeader.svelte';
	import Section from '#lib/components/Section.svelte';
	import StatusDot from '#lib/components/StatusDot.svelte';
	import { Button } from '#lib/components/ui/button/index.js';
	import { allowPasswords, server } from '#lib/host.svelte.js';

	const change = () =>
		attempt(allowPasswords(!server.allowsPasswords), server.allowsPasswords ? 'Only invites work now' : 'Passwords work again');
</script>

<PageHeader title="Security" description="Who can reach your agents." />

<Section title="Adding devices">
	<div class="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-lg border bg-card p-4 text-sm">
		<div class="min-w-0 flex-1 basis-60">
			<h3 class="flex items-center gap-2 font-medium">
				Agent passwords
				<span class="flex items-center gap-1.5 text-xs font-normal text-muted-foreground">
					<StatusDot color={server.allowsPasswords ? 'green' : 'gray'} />{server.allowsPasswords ? 'On' : 'Off'}
				</span>
			</h3>
			<p class="mt-0.5 text-muted-foreground">
				Turn them off if this server can be reached from the internet. Devices are then only added with a QR code, and the ones
				already added stay added.
			</p>
		</div>
		<Button variant="outline" onclick={change}>{server.allowsPasswords ? 'Turn off' : 'Turn on'}</Button>
	</div>
</Section>

<Section title="Devices">
	<DeviceTable />
</Section>
