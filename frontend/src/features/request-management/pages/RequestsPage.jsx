import { useState } from "react";
import { useNavigate } from "react-router";
import { useRequests } from "../hooks/useRequests";

const Requests = () => {
  const navigate = useNavigate();
  const [activeFilter, setActiveFilter] = useState(0);

  const { data: requests, isLoading } = useRequests();

  // const requests = [
  //   {
  //     name: "Juan Dela Cruz",
  //     lrn: "123456789012",
  //     academic_year: "2025-2026",
  //     purpose: "Employment",
  //     status: "Approved",
  //   },
  //   {
  //     name: "Maria Santos",
  //     lrn: "987654321098",
  //     academic_year: "2025-2026",
  //     purpose: "Employment",
  //     status: "Pending",
  //   },
  //   {
  //     name: "John Reyes",
  //     lrn: "456789123456",
  //     academic_year: "2024-2025",
  //     purpose: "Employment",
  //     status: "Released",
  //   },
  //   {
  //     name: "Angela Garcia",
  //     lrn: "741852963147",
  //     academic_year: "2025-2026",
  //     purpose: "Employment",
  //     status: "Processing",
  //   },
  //   {
  //     name: "Mark Lopez",
  //     lrn: "852963741258",
  //     academic_year: "2023-2024",
  //     purpose: "Employment",
  //     status: "Rejected",
  //   },
  // ];

  const statusColors = {
    Approved: "bg-green-100 text-green-700",
    Pending: "bg-yellow-100 text-yellow-700",
    Released: "bg-emerald-100 text-emerald-700",
    Processing: "bg-blue-100 text-blue-700",
    Rejected: "bg-red-100 text-red-700",
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-col space-y-2">
        <span className="text-xl font-semibold">Request Management</span>
        <p className="text-slate-800 text-sm">
          Monitor and validate document issuance requests from requestors.
        </p>
      </div>

      <div className="flex flex-wrap gap-2">
        {[
          "All Requests",
          "Pending Action",
          "Approved",
          "Processing",
          "Completed",
          "Rejected",
        ].map((filter, i) => (
          <button
            className={`px-4 py-1 rounded-full ${activeFilter === i ? "bg-green-700 text-white" : "bg-green-800/10"}  text-sm font-`}
            onClick={() => {
              setActiveFilter(i);
            }}
          >
            {filter}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-3 gap-6">
        <div className="p-4 rounded-xl space-y-2 shadow-md border bg-white">
          <div className="text-sm tracking-widest">TOTAL REQUESTS</div>
          <div>
            <span className="font-bold">
              {isLoading ? "Loading..." : requests?.length}
            </span>
          </div>
        </div>
        <div className="p-4 rounded-xl space-y-2 shadow-md border bg-white">
          <div className="text-sm tracking-widest">PENDING STATUS</div>
          <div>
            <span className="font-bold">
              {isLoading
                ? "Loading..."
                : requests?.filter((request) => request.status === "Pending")
                    .length}
            </span>
          </div>
        </div>
        <div className="p-4 rounded-xl space-y-2 shadow-md border bg-white">
          <div className="text-sm tracking-widest">COMPLETED</div>
          <div>
            <span className="font-bold">
              {isLoading
                ? "Loading..."
                : requests?.filter((request) => request.status === "Completed")
                    .length}
            </span>
          </div>
        </div>
      </div>
      <div>
        <div className="overflow-x-auto rounded-xl border bg-white shadow">
          <table className="min-w-full text-sm">
            <thead className="bg-green-800/10 border-b">
              <tr>
                {["Name", "LRN", "Academic year", "Purpose", "Status"].map(
                  (title) => (
                    <th className="px-6 py-4 text-left text-base font-bold text-green-700">
                      {title}
                    </th>
                  ),
                )}
              </tr>
            </thead>

            <tbody className="divide-y divide-gray-200 text-[15px] text-gray-700">
              {isLoading ? (
                <tr>
                  <td colSpan={5} className="px-6 py-16 text-center">
                    <div className="flex flex-col items-center gap-3 text-gray-500">
                      <div className="h-8 w-8 animate-spin rounded-full border-4 border-green-100 border-t-green-700" />
                      <span className="text-sm">Loading requests...</span>
                    </div>
                  </td>
                </tr>
              ) : requests?.length > 0 ? (
                requests.map((request, index) => (
                  <tr
                    key={index}
                    onClick={() => navigate(`/admin/requests/${request._id}`)}
                    className="cursor-pointer hover:bg-green-50 transition-colors"
                  >
                    <td className="px-6 py-4">{request.name}</td>
                    <td className="px-6 py-4">{request.lrn}</td>
                    <td className="px-6 py-4">{request.academic_year}</td>
                    <td className="px-6 py-4">{request.purpose}</td>
                    <td className="px-6 py-4">
                      <span
                        className={`inline-flex rounded-full px-3 py-1 text-xs font-semibold ${statusColors[request.status]}`}
                      >
                        {request.status}
                      </span>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={5} className="px-6 py-16 text-center">
                    <div className="flex flex-col items-center">
                      <svg
                        className="mb-3 h-12 w-12 text-gray-300"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth={1.5}
                        viewBox="0 0 24 24"
                      >
                        <path
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          d="M19.5 8.25v10.5A2.25 2.25 0 0117.25 21H6.75A2.25 2.25 0 014.5 18.75V5.25A2.25 2.25 0 016.75 3h7.19a2.25 2.25 0 011.59.66l3.31 3.31a2.25 2.25 0 01.66 1.59z"
                        />
                      </svg>

                      <h3 className="text-lg font-semibold text-gray-700">
                        No requests found
                      </h3>

                      <p className="mt-1 text-sm text-gray-500">
                        Student requests will appear here once they are
                        submitted.
                      </p>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

export default Requests;
