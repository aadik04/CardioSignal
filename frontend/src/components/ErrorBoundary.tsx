import { Component, type ReactNode } from "react";
import { Button, Notice } from "./ui";

/** Keeps the shell usable when a page fails to render, and says what went wrong. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  override state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  override render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="space-y-3">
        <Notice kind="error">This page could not be displayed: {this.state.error.message}</Notice>
        <Button onClick={() => this.setState({ error: null })}>Try again</Button>
      </div>
    );
  }
}
