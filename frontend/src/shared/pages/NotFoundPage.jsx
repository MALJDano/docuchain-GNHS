import { ArrowLeft, CircleAlert } from "lucide-react";
import { Link } from "react-router";

export default function NotFoundPage() {
  return (
    <main className="flex min-h-svh items-center justify-center bg-background px-6">
      <div className="flex w-full max-w-md flex-col items-center text-center">
        {/* Icon */}
        <div className="mb-6 flex size-14 items-center justify-center rounded-2xl bg-accent text-accent-foreground">
          <CircleAlert className="size-7" strokeWidth={1.75} />
        </div>

        {/* Error code */}
        <p className="mb-2 text-sm font-medium tracking-widest text-primary uppercase">
          Error 404
        </p>

        {/* Heading */}
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
          Page not found
        </h1>

        {/* Description */}
        <p className="mt-3 max-w-sm text-sm leading-6 text-muted-foreground">
          The page you're looking for doesn't exist or may have been moved.
          Check the URL or return to the homepage.
        </p>

        {/* Actions */}
        <div className="mt-8 flex flex-col gap-3 sm:flex-row">
          <Link
            to="/"
            className="inline-flex h-10 items-center justify-center gap-2 rounded-md bg-primary px-5 text-sm font-medium text-primary-foreground shadow-sm transition-colors hover:bg-primary/90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
          >
            <ArrowLeft className="size-4" />
            Back to home
          </Link>
        </div>
      </div>
    </main>
  );
}
