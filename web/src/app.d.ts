// See https://svelte.dev/docs/kit/types#app.d.ts
// for information about these interfaces
declare global {
	namespace App {
		// interface Error {}
		// interface Locals {}
		// interface PageData {}
		interface PageState {
			/** Whether an agent's page starts with the QR code for a device. */
			connectsDevice?: boolean;
		}
		// interface Platform {}
	}
}

export {};
