const relative = new Intl.RelativeTimeFormat('en', { numeric: 'auto' });
const calendar = new Intl.DateTimeFormat('en', { dateStyle: 'medium' });

/** Such as "4 minutes ago". */
export function timeAgo(date: Date, now = Date.now()): string {
	const minutes = Math.round((date.getTime() - now) / 60_000);
	if (minutes > -1) return 'just now';
	if (minutes > -60) return relative.format(minutes, 'minute');
	if (minutes > -24 * 60) return relative.format(Math.round(minutes / 60), 'hour');
	return relative.format(Math.round(minutes / 60 / 24), 'day');
}

/** Time since then, such as "1:05". */
export function duration(since: Date, now: number): string {
	const seconds = Math.max(0, Math.floor((now - since.getTime()) / 1000));
	return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

export const formatDate = (date: Date) => calendar.format(date);

const day = new Intl.DateTimeFormat('en', { weekday: 'long', month: 'long', day: 'numeric' });
const dayAndYear = new Intl.DateTimeFormat('en', { dateStyle: 'long' });
const time = new Intl.DateTimeFormat('en', { timeStyle: 'short' });

/** Such as "Today" or "Monday, December 28". */
export function formatDay(date: Date): string {
	const today = new Date();
	const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
	if (date.toDateString() === today.toDateString()) return 'Today';
	if (date.toDateString() === yesterday.toDateString()) return 'Yesterday';
	return (date.getFullYear() === today.getFullYear() ? day : dayAndYear).format(date);
}

/** Such as "9:01 PM". */
export const formatTime = (date: Date) => time.format(date);
