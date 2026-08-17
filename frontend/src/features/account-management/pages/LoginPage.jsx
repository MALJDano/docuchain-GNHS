import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";

import { Button } from "@/shared/components/ui/button";
import { Input } from "@/shared/components/ui/input";
import { Field, FieldLabel, FieldError } from "@/shared/components/ui/field";

import gulodBg from "@/assets/images/gulodBG.jpg";
import gulodLogo from "@/assets/images/gulodLogo.png";

import { Link } from "react-router";
import { useLogin } from "../hooks/useAuth";

const formSchema = z.object({
  email: z
    .string()
    .min(1, "Email is required")
    .email("Please enter a valid email"),

  password: z.string().min(1, "Password is required"),
  // .min(8, "Password must be at least 8 characters"),
});

export default function Login() {
  const login = useLogin();

  const form = useForm({
    resolver: zodResolver(formSchema),
    defaultValues: {
      email: "",
      password: "",
    },
  });

  const onSubmit = async (data) => {
    await login.mutate(data);
  };

  return (
    <div className="h-screen p-4">
      <div className="absolute inset-0 -z-10 h-full">
        <img src={gulodBg} alt="" className="size-full object-cover blur-sm" />

        <div className="absolute inset-0 bg-primary/70" />
      </div>

      <div className="flex h-full flex-col items-center justify-center gap-5">
        <div className="size-25">
          <img src={gulodLogo} alt="Gulod" />
        </div>

        <div className="w-full max-w-md rounded-md bg-card p-6">
          <h1 className="mb-4 text-center text-lg">Sign in</h1>

          <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4">
            <Field>
              <FieldLabel htmlFor="email" className="text-xs">
                Email
              </FieldLabel>

              <Input
                id="email"
                type="email"
                placeholder="Enter your email"
                className="border-none bg-accent"
                {...form.register("email")}
                disabled={login.isPending}
              />

              {form.formState.errors.email && (
                <FieldError>{form.formState.errors.email.message}</FieldError>
              )}
            </Field>

            <Field>
              <FieldLabel htmlFor="password" className="text-xs">
                Password
              </FieldLabel>

              <Input
                id="password"
                type="password"
                placeholder="Enter your password"
                className="border-none bg-accent"
                {...form.register("password")}
                disabled={login.isPending}
              />

              {form.formState.errors.password && (
                <FieldError>
                  {form.formState.errors.password.message}
                </FieldError>
              )}
            </Field>

            {login.isError && (
              <FieldError>
                {login.error?.response?.data?.message ||
                  "Invalid email or password."}
              </FieldError>
            )}

            <Button type="submit" className="w-full" disabled={login.isPending}>
              {login.isPending ? "Logging in..." : "Login"}
            </Button>

            <div className="text-center text-xs text-muted-foreground">
              <Link to="/forgot-password">Forgot Password?</Link>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
