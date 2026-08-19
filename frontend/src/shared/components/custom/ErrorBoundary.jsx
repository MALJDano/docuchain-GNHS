import React from "react";
import { AlertTriangle, RotateCcw, RefreshCw } from "lucide-react";

class ErrorBoundary extends React.Component {
  state = {
    hasError: false,
    error: null,
  };

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      error,
    };
  }

  componentDidCatch(error, errorInfo) {
    console.error("React Error Boundary:", error);
    console.error("Component Stack:", errorInfo.componentStack);
  }

  handleRetry = () => {
    this.setState({
      hasError: false,
      error: null,
    });
  };

  handleReload = () => {
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <ErrorFallback
          error={this.state.error}
          onRetry={this.handleRetry}
          onReload={this.handleReload}
        />
      );
    }

    return this.props.children;
  }
}

function ErrorFallback({ error, onRetry, onReload }) {
  const isDev = import.meta.env?.DEV;

  return (
    <main className="min-h-screen bg-background text-foreground flex items-center justify-center p-6">
      <div className="w-full max-w-lg">
        {/* Error card */}
        <div className="rounded-2xl border border-border bg-card shadow-sm overflow-hidden">
          <div className="p-8 sm:p-10">
            {/* Icon */}
            <div className="mb-6 flex size-12 items-center justify-center rounded-xl bg-destructive/10 text-destructive">
              <AlertTriangle className="size-6" />
            </div>

            {/* Heading */}
            <div className="space-y-2">
              <p className="text-sm font-medium text-destructive">
                Something went wrong
              </p>

              <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
                We couldn't load this page
              </h1>

              <p className="text-sm leading-6 text-muted-foreground">
                An unexpected error occurred while rendering this page. You can
                try again or reload the application.
              </p>
            </div>

            {/* Actions */}
            <div className="mt-7 flex flex-col gap-2 sm:flex-row">
              <button
                type="button"
                onClick={onRetry}
                className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <RotateCcw className="size-4" />
                Try again
              </button>

              <button
                type="button"
                onClick={onReload}
                className="inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-border bg-background px-4 text-sm font-medium transition-colors hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <RefreshCw className="size-4" />
                Reload page
              </button>
            </div>
          </div>

          {/* Developer error */}
          {isDev && error && (
            <details className="border-t border-border">
              <summary className="cursor-pointer px-8 py-4 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted/50 sm:px-10">
                Developer details
              </summary>

              <div className="border-t border-border bg-muted/30 p-5 sm:p-6">
                <div className="rounded-lg border border-border bg-background p-4">
                  <p className="font-mono text-xs font-semibold text-destructive">
                    {error.name}
                  </p>

                  <p className="mt-2 font-mono text-xs leading-5 text-foreground">
                    {error.message}
                  </p>

                  {error.stack && (
                    <pre className="mt-4 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-3 font-mono text-[11px] leading-5 text-muted-foreground">
                      {error.stack}
                    </pre>
                  )}
                </div>
              </div>
            </details>
          )}
        </div>

        {/* Small footer */}
        <p className="mt-4 text-center text-xs text-muted-foreground">
          If the problem persists, please contact support.
        </p>
      </div>
    </main>
  );
}

export default ErrorBoundary;
