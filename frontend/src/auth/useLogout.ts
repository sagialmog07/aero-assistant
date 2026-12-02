import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";

import { api, unwrap } from "../api/client";
import { clearDrafts } from "../reports/draft";

/** Ends this device's session and forgets everything the app loaded. */
export function useLogout() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/auth/logout")),
    // Also when the server is unreachable: the screen must not keep showing data.
    onSettled: () => {
      queryClient.clear();
      clearDrafts();
      navigate("/login", { replace: true });
    },
  });
}
