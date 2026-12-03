import { Controller, useForm } from "react-hook-form";
// import { zodResolver } from "@hookform/resolvers/zod";
// import z from "zod";
import { toast } from "sonner";
import { useRef } from "react";
import { useNavigate } from "react-router";

import { Button } from "@/shared/components/ui/button";
import { Input } from "@/shared/components/ui/input";
import { Field, FieldLabel, FieldError } from "@/shared/components/ui/field";

import gulodBg from "@/assets/images/gulodBG.jpg";
import gulodLogo from "@/assets/images/gulodLogo.png";

import {
  useRequestorLogin,
  useVerifyRequestorOtp,
} from "../hooks/useRequestorAuth";

function RequestorLogin() {
  return (
    <div className="h-screen p-4">
      {/* Background */}
      <div className="absolute inset-0 -z-10 h-full">
        <img src={gulodBg} alt="" className="size-full object-cover blur-sm" />

        <div className="absolute inset-0 bg-primary/70" />
      </div>

      {/* Content */}
      <div className="flex h-full flex-col items-center justify-center gap-5">
        {/* Logo */}
        <div className="size-25">
          <img src={gulodLogo} alt="Gulod National Highschool" />
        </div>

        <EmailForm />
      </div>
    </div>
  );
}

export default RequestorLogin;

const OTPInput = ({ email, onBack }) => {
  const navigate = useNavigate();

  const length = 6;
  const inputsRef = useRef([]);

  const { handleSubmit, control, setValue, watch } = useForm({
    defaultValues: {
      otp: Array(length).fill(""),
    },
  });

  const otp = watch("otp");

  const verifyOtp = useVerifyRequestorOtp();

  // Intentionally true during development.
  const isOtpComplete = true;

  const handleChange = (value, index, onChange) => {
    if (!/^[0-9]?$/.test(value)) return;

    const newOtp = [...otp];
    newOtp[index] = value;

    setValue("otp", newOtp, {
      shouldValidate: true,
    });

    onChange(newOtp);

    if (value && index < length - 1) {
      inputsRef.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (e, index) => {
    if (e.key === "Backspace" && !otp[index] && index > 0) {
      inputsRef.current[index - 1]?.focus();
    }
  };

  const onSubmit = async (data) => {
    try {
      const otpString = data.otp.join("");

      // Intentionally disabled during development.
      // if (!isOtpComplete || otpString.length !== length) return;

      await verifyOtp.mutateAsync({
        email,
        otp: otpString,
      });

      navigate("/requestor/dashboard");

      toast.success("Logged in successfully");
    } catch (error) {
      toast.error(
        error?.response?.data?.message || error?.message || "Invalid OTP.",
      );
    }
  };

  return (
    <div className="w-full max-w-md rounded-md bg-card p-6">
      <form onSubmit={handleSubmit(onSubmit)} className="space-y-5">
        <h1 className="text-center text-lg">Enter OTP</h1>

        <p className="text-center text-xs text-muted-foreground">
          Enter the 6-digit code sent to your email.
        </p>

        <Controller
          control={control}
          name="otp"
          render={({ field }) => (
            <div className="flex justify-center gap-2 sm:gap-3">
              {field.value.map((digit, index) => (
                <Input
                  key={index}
                  type="text"
                  inputMode="numeric"
                  maxLength={1}
                  value={digit}
                  onChange={(e) =>
                    handleChange(e.target.value, index, field.onChange)
                  }
                  onKeyDown={(e) => handleKeyDown(e, index)}
                  ref={(el) => {
                    inputsRef.current[index] = el;
                  }}
                  className="size-10 border-none bg-accent p-0 text-center text-sm sm:size-11"
                  disabled={verifyOtp.isPending}
                />
              ))}
            </div>
          )}
        />

        {verifyOtp.isError && (
          <FieldError className="text-center">
            {verifyOtp.error.message || "Invalid or expired OTP."}
          </FieldError>
        )}

        <Button
          type="submit"
          className="w-full"
          disabled={!isOtpComplete || verifyOtp.isPending}
        >
          {verifyOtp.isPending ? "Verifying OTP..." : "Verify OTP"}
        </Button>

        <Button
          type="button"
          variant="secondary"
          className="w-full"
          onClick={onBack}
          disabled={verifyOtp.isPending}
        >
          ← Back to Email
        </Button>
      </form>
    </div>
  );
};

const EmailForm = () => {
  const navigate = useNavigate();

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm({
    // resolver: zodResolver(
    //   z.object({
    //     email: z
    //       .string()
    //       .trim()
    //       .min(1, "Email is required")
    //       .email("Please enter a valid email"),
    //   }),
    // ),
    defaultValues: {
      email: "",
    },
  });

  const getOtp = useRequestorLogin();

  const onSubmit = async (data) => {
    try {
      await getOtp.mutateAsync(data);

      toast.success(
        "If this email address is registered, a sign-in code has been sent to it.",
      );
    } catch (error) {
      toast.error(
        error?.response?.data?.message ||
          error?.message ||
          "Error sending OTP.",
      );
    }
  };

  const handleBack = () => {
    getOtp.reset();
  };

  const handleLoginAsAdmin = () => {
    navigate("/admin/login");
  };

  return (
    <>
      {!getOtp.isSuccess ? (
        <div className="w-full max-w-md rounded-md bg-card p-6">
          <h1 className="mb-4 text-center text-lg">Requestor Login</h1>

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            <Field>
              <FieldLabel htmlFor="email" className="text-xs">
                Email
              </FieldLabel>

              <Input
                id="email"
                type="email"
                placeholder="Enter your email"
                className="border-none bg-accent"
                {...register("email")}
                disabled={getOtp.isPending}
              />

              {errors.email && <FieldError>{errors.email.message}</FieldError>}
            </Field>

            {getOtp.isError && (
              <FieldError>
                {getOtp.error?.response?.data?.message || "Error sending OTP."}
              </FieldError>
            )}

            <Button
              type="submit"
              className="w-full"
              disabled={getOtp.isPending}
            >
              {getOtp.isPending ? "Sending OTP..." : "Get OTP"}
            </Button>

            <div className="relative">
              <div className="absolute inset-0 flex items-center">
                <span className="w-full border-t" />
              </div>

              <div className="relative flex justify-center text-xs uppercase">
                <span className="bg-card px-3 text-muted-foreground">or</span>
              </div>
            </div>

            <Button
              type="button"
              variant="secondary"
              className="w-full"
              onClick={handleLoginAsAdmin}
              disabled={getOtp.isPending}
            >
              Login as Admin
              <span className="ml-1">→</span>
            </Button>
          </form>
        </div>
      ) : (
        <OTPInput email={getOtp.variables?.email} onBack={handleBack} />
      )}
    </>
  );
};
