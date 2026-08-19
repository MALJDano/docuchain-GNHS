import NewRequestForm from "../components/NewRequestForm";

const NewRequestPage = () => {
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-1">
        <span className="text-3xl font-semibold">Create a New request</span>
        <span className="text-slate-600">
          Complete the required information to submit a request. Please ensure
          all details are accurate before sending.
        </span>
      </div>
      <NewRequestForm />
    </div>
  );
};

export default NewRequestPage;
