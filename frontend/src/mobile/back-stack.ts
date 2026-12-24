/**
 * LIFO registry for dismissible views (navigation drawer, confirmation dialogs,
 * passage viewer, student detail) so the Android hardware back button closes them before navigating
 * (docs/design/mobile.md section 4.8).
 */
export type BackDismissHandler = () => boolean;

const handlers: BackDismissHandler[] = [];

export function registerBackHandler(handler: BackDismissHandler): () => void {
  handlers.push(handler);
  return () => {
    const index = handlers.lastIndexOf(handler);
    if (index >= 0) handlers.splice(index, 1);
  };
}

export function runBackHandlers(): boolean {
  for (let i = handlers.length - 1; i >= 0; i--) {
    if (handlers[i]()) return true;
  }
  return false;
}
