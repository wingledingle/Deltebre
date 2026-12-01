import { Component, type ReactNode } from "react";

/** Last line of defense: an unexpected error shows a recoverable message instead of a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error) { console.warn("UI error:", error.message); }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" className="mx-auto mt-24 max-w-md px-6 text-center">
        <h1 className="font-display text-2xl font-bold">Something went wrong</h1>
        <p className="mt-2 text-stone-600 dark:text-stone-400">That link or view couldn't be shown. The rest of the calendar is fine.</p>
        <a href="/" className="btn-primary mt-6">Back to today's events</a>
      </div>
    );
  }
}
