<script lang="ts">
	import { DropdownMenu as Menu } from 'bits-ui';
	import { mode, setMode } from 'mode-watcher';
	import MenuIcon from '#lib/components/MenuIcon.svelte';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.js';

	let { signOut }: { signOut: () => void } = $props();
</script>

<DropdownMenu.Root>
	<DropdownMenu.Trigger
		aria-label="Menu"
		class="grid size-8 place-items-center rounded outline-none hover:bg-white/10 focus-visible:ring-2 focus-visible:ring-white aria-expanded:bg-white/15"
	>
		<MenuIcon />
	</DropdownMenu.Trigger>
	<DropdownMenu.Content align="end" class="w-52">
		<DropdownMenu.Group>
			<DropdownMenu.GroupHeading>Appearance</DropdownMenu.GroupHeading>
			<!-- One item that looks like a switch, so it works with the arrow keys too. The menu stays open to show the change. -->
			<Menu.CheckboxItem
				closeOnSelect={false}
				bind:checked={() => mode.current === 'dark', (isDark) => setMode(isDark ? 'dark' : 'light')}
				class="group flex cursor-default items-center justify-between rounded-md px-1.5 py-1.5 text-sm outline-none select-none data-highlighted:bg-accent"
			>
				Dark mode
				<span class="flex h-4.5 w-8 items-center rounded-full bg-input p-0.5 transition-colors group-aria-checked:bg-green-600">
					<span class="size-3.5 rounded-full bg-white transition-transform group-aria-checked:translate-x-3.5"></span>
				</span>
			</Menu.CheckboxItem>
		</DropdownMenu.Group>
		<DropdownMenu.Separator />
		<DropdownMenu.Item variant="destructive" onSelect={signOut}>Sign out</DropdownMenu.Item>
	</DropdownMenu.Content>
</DropdownMenu.Root>
