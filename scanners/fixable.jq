# From osv-scanner's JSON, one line for each known weakness that has a fix where the package comes
# from. A fix in another Debian release, for example, is not one we can take.
[
  .results[]?.packages[]
  | .package as $package
  | .vulnerabilities[]
  | [
      .affected[]?
      | select(.package.ecosystem == $package.ecosystem and .package.name == $package.name)
      | .ranges[]?
      | select(.type != "GIT") # a commit that nobody has released yet
      | .events[]?.fixed // empty
    ] as $fixes
  | select($fixes | length > 0)
  | "\($package.name) \($package.version) (\($package.ecosystem)): \(.id), fixed in \($fixes | unique | join(" or "))"
]
| unique[]
