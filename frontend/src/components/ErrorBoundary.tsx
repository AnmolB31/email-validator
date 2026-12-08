import { Component, type ErrorInfo, type ReactNode } from "react";
import { ErrorPage } from "./ErrorPage";

type Props = {
  children: ReactNode;
  /** The error clears when this changes, e.g. on navigation with the browser's back button */
  resetKey?: string;
};
type State = { error: Error | null };

// After a deploy, a tab opened earlier asks for page files that no longer exist
const STALE_BUILD = /dynamically imported module|Importing a module script failed|Loading chunk/i;

/** Shows an error page instead of a blank screen when a page crashes while rendering. */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Page crashed:", error, info.componentStack);
  }

  componentDidUpdate(prev: Props) {
    if (this.state.error && prev.resetKey !== this.props.resetKey) this.setState({ error: null });
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return STALE_BUILD.test(error.message) ? (
      <ErrorPage
        code="Update available"
        mood="updated"
        title="Vali-Mail has been updated"
        description="Press Try again to load the latest version. Nothing you saved is lost."
        retry
      />
    ) : (
      <ErrorPage
        code="Error"
        mood="broken"
        title="Something went wrong"
        description="This page ran into a problem. Try again, or go back to the home page. If it keeps happening, contact support."
        retry
      />
    );
  }
}
