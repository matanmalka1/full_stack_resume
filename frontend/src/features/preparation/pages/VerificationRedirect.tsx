import { Navigate } from "react-router-dom";

import { routePaths } from "@/navigation/routePaths";
import { useRequiredParam } from "@/navigation/useRequiredParam";

/* The address of a step that no longer exists. Creating the draft was once a screen of
   its own between the analysis and the editor; the analysis step now carries that
   command, so an old link or bookmark lands there. */
export const VerificationRedirect = () => {
  const applicationId = useRequiredParam("applicationId");
  return <Navigate replace to={routePaths.analysis(applicationId)} />;
};
