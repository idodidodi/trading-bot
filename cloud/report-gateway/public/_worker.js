// No access to secrets or storage. Only the bound Worker can authorize a request.
export default {
  fetch(request, env) {
    return env.DOWNLOADS.fetch(request)
  }
}
