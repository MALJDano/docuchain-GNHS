import { ArrowLeft, CircleAlert } from "lucide-react";
import { useNavigate } from "react-router";
import { Button } from "../components/ui/button";

export default function NotFoundPage() {
  const navigate = useNavigate();

  return (
    <main className="flex min-h-svh items-center justify-center bg-background px-6">
      <div className="flex w-full max-w-lg flex-col items-center text-center">
        <div className="mb-6 flex size-12 items-center justify-center rounded-xl border bg-muted/50 text-muted-foreground">
          <CircleAlert className="size-6" strokeWidth={1.75} />
        </div>

        <p className="mb-2 text-sm font-medium tracking-widest text-muted-foreground uppercase">
          Error 404
        </p>

        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
          Page not found
        </h1>

        <p className="mt-3 max-w-md text-sm leading-6 text-muted-foreground">
          The page you're looking for doesn't exist or may have been moved. You
          can go back to the previous page and try again.
        </p>

        <div className="mt-8">
          <Button onClick={() => navigate(-1)} size="default">
            <ArrowLeft />
            Go back
          </Button>
        </div>
      </div>
    </main>
  );
}
