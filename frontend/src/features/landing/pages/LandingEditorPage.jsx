import { useState } from "react";
import { Navigate } from "react-router";
import { useFieldArray, useForm } from "react-hook-form";
import { ExternalLink, Plus, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { useMe } from "@/features/account-management/hooks/useAuth";
import { Button } from "@/shared/components/ui/button";
import { Input } from "@/shared/components/ui/input";
import { Field, FieldError, FieldLabel } from "@/shared/components/ui/field";
import { useLanding, useSaveLanding } from "../hooks/useLanding";

const groups = [
  {
    title: "Page identity",
    fields: [
      ["page_title", "Page title / school name", 200],
      ["logo_url", "Logo URL (blank uses school logo)", 2048],
    ],
  },
  {
    title: "Introduction",
    fields: [
      ["headline", "Headline", 200],
      ["introduction", "Introduction", 3000, true],
      ["hero_image_url", "Cover image URL (blank uses school photo)", 2048],
      ["hero_image_alt", "Cover image description", 200],
    ],
  },
  {
    title: "Calls to action",
    fields: [
      ["primary_label", "Primary button label", 80],
      ["primary_href", "Primary button link", 2048],
      ["secondary_label", "Secondary button label", 80],
      ["secondary_href", "Secondary button link", 2048],
    ],
  },
  {
    title: "Information and footer",
    fields: [
      ["sections_title", "Information heading", 200],
      ["footer", "Footer text", 1000, true],
    ],
  },
];

function validateUrl(value) {
  if (!value) return true;
  if (/[\s\\]/.test(value))
    return "Use a site-relative path or an HTTP(S) URL.";
  if (value.startsWith("/") && !value.startsWith("//")) return true;
  try {
    const url = new URL(value);
    if (
      ["http:", "https:"].includes(url.protocol) &&
      url.hostname &&
      !url.username
    )
      return true;
  } catch {
    return "Use a site-relative path or an HTTP(S) URL.";
  }
  return "Use a site-relative path or an HTTP(S) URL.";
}

function ContentForm({ content }) {
  const {
    register,
    control,
    handleSubmit,
    reset,
    formState: { errors, isDirty },
  } = useForm({ defaultValues: content });
  const { fields, append, remove } = useFieldArray({
    control,
    name: "sections",
  });
  const save = useSaveLanding();
  const [saved, setSaved] = useState(false);

  const submit = async (values) => {
    try {
      const result = await save.mutateAsync(values);
      reset(result);
      setSaved(true);
      toast.success("Landing page published.");
    } catch (error) {
      toast.error(error.message || "Could not save the landing page.");
    }
  };

  return (
    <form onSubmit={handleSubmit(submit)} className="max-w-4xl space-y-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold">Landing Page</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Public homepage content
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            href="/"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-md border bg-white px-3 py-2 text-sm"
          >
            <ExternalLink size={16} />
            View homepage
          </a>
          <Button type="submit" disabled={!isDirty || save.isPending}>
            <Save size={16} />
            {save.isPending ? "Publishing..." : "Save and publish"}
          </Button>
        </div>
      </div>
      <fieldset disabled={save.isPending} className="space-y-8">
        {groups.map((group) => (
          <section key={group.title} className="border-t pt-5">
            <h2 className="mb-4 font-semibold">{group.title}</h2>
            <div className="grid gap-4 sm:grid-cols-2">
              {group.fields.map(([name, label, maxLength, multiline]) => {
                const isUrl = name.endsWith("_url") || name.endsWith("_href");
                const options = {
                  required: name.endsWith("_url")
                    ? false
                    : "This field is required.",
                  maxLength,
                  validate: isUrl ? validateUrl : undefined,
                };
                return (
                  <Field
                    key={name}
                    className={multiline ? "sm:col-span-2" : ""}
                  >
                    <FieldLabel htmlFor={name}>{label}</FieldLabel>
                    {multiline ? (
                      <textarea
                        id={name}
                        rows={4}
                        maxLength={maxLength}
                        className="w-full rounded-md border bg-white p-3 text-sm"
                        {...register(name, options)}
                      />
                    ) : (
                      <Input
                        id={name}
                        className="bg-white"
                        maxLength={maxLength}
                        {...register(name, options)}
                      />
                    )}
                    {errors[name] && (
                      <FieldError>{errors[name].message}</FieldError>
                    )}
                  </Field>
                );
              })}
            </div>
          </section>
        ))}
        <section className="border-t pt-5">
          <h2 className="mb-4 font-semibold">Information sections</h2>
          <div className="space-y-5">
            {fields.map((field, index) => (
              <div key={field.id} className="grid gap-3 border-b pb-5">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-medium">Section {index + 1}</h3>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    title="Remove section"
                    aria-label={`Remove section ${index + 1}`}
                    disabled={fields.length <= 1}
                    onClick={() => remove(index)}
                  >
                    <Trash2 size={16} />
                  </Button>
                </div>
                <Field>
                  <FieldLabel htmlFor={`section-title-${field.id}`}>
                    Title
                  </FieldLabel>
                  <Input
                    id={`section-title-${field.id}`}
                    className="bg-white"
                    maxLength={200}
                    {...register(`sections.${index}.title`, {
                      required: "Title is required.",
                      maxLength: 200,
                    })}
                  />
                  {errors.sections?.[index]?.title && (
                    <FieldError>
                      {errors.sections[index].title.message}
                    </FieldError>
                  )}
                </Field>
                <Field>
                  <FieldLabel htmlFor={`section-text-${field.id}`}>
                    Description
                  </FieldLabel>
                  <textarea
                    id={`section-text-${field.id}`}
                    rows={3}
                    maxLength={2000}
                    className="w-full rounded-md border bg-white p-3 text-sm"
                    {...register(`sections.${index}.text`, {
                      required: "Description is required.",
                      maxLength: 2000,
                    })}
                  />
                  {errors.sections?.[index]?.text && (
                    <FieldError>
                      {errors.sections[index].text.message}
                    </FieldError>
                  )}
                </Field>
              </div>
            ))}
          </div>
          <Button
            type="button"
            variant="outline"
            className="mt-4"
            disabled={fields.length >= 6}
            onClick={() => append({ title: "", text: "" })}
          >
            <Plus size={16} />
            Add section
          </Button>
        </section>
      </fieldset>
      <div aria-live="polite" className="text-sm">
        {save.isError && (
          <p role="alert" className="text-destructive">
            {save.error.message || "Could not publish. Please try again."}
          </p>
        )}
        {saved && !isDirty && (
          <p className="text-green-800">
            Published. The homepage is up to date.
          </p>
        )}
        {isDirty && (
          <p className="text-muted-foreground">You have unpublished changes.</p>
        )}
      </div>
      <Button type="submit" disabled={!isDirty || save.isPending}>
        <Save size={16} />
        {save.isPending ? "Publishing..." : "Save and publish"}
      </Button>
    </form>
  );
}

export default function LandingEditorPage() {
  const { data: user } = useMe();
  const { data, isPending, isError, refetch } = useLanding();
  if (user?.role !== "Admin") return <Navigate to="/admin/home" replace />;
  if (isPending) return <p role="status">Loading homepage content...</p>;
  if (isError)
    return (
      <div role="alert">
        <p>Could not load homepage content.</p>
        <Button onClick={() => refetch()} variant="outline">
          Try again
        </Button>
      </div>
    );
  return <ContentForm content={data} />;
}
