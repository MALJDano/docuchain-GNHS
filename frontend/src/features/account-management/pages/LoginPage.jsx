import gulodBg from "@/assets/images/gulodBG.jpg";
import gulodLogo from "@/assets/images/gulodLogo.png";
import { Button } from "@/shared/components/ui/button";
import { Field, FieldLabel } from "@/shared/components/ui/field";
import { Input } from "@/shared/components/ui/input";
import { Link } from "react-router";

const LoginPage = () => {
  return (
    <div className="h-screen p-4">
      <div className="h-full absolute inset-0 -z-10">
        <img src={gulodBg} className="size-full object-cover blur-md" />
        <div className="absolute inset-0 bg-primary/70" />
      </div>
      <div className="flex flex-col gap-5 justify-center items-center h-full">
        <div className="size-25">
          <img src={gulodLogo} alt="" />
        </div>
        <div className="bg-card rounded-md p-6 w-full max-w-md">
          <h1 className="text-center text-lg">Sign in</h1>
          <div className="space-y-4">
            <Field>
              <FieldLabel htmlFor="input-field-email" className="text-xs">
                Email
              </FieldLabel>
              <Input
                id="input-field-email"
                type="email"
                placeholder="Enter your email"
                className="bg-accent border-none"
              />
            </Field>
            <Field>
              <FieldLabel htmlFor="input-field-password" className="text-xs">
                Password
              </FieldLabel>
              <Input
                id="input-field-password"
                type="password"
                placeholder="Enter your password"
                className="bg-accent border-none"
              />
            </Field>
            <Button className="w-full">Login</Button>

            <div className="text-center text-xs text-muted-foreground">
              <Link to={""}>Forgot Password?</Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default LoginPage;
