# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

PYTHON_COMPAT=( python3_{12..15} )
PYTHON_REQ_USE="threads(+)"
inherit python-any-r1 scons-utils toolchain-funcs

# Commit referenced by the upstream v2.11.0 release tag.
RMLINT_COMMIT="fd20430ef830eab25b5726df8498a04d9a4b804f"
DESCRIPTION="Find duplicate files and other filesystem lint"
HOMEPAGE="https://github.com/sahib/rmlint"
SRC_URI="https://github.com/sahib/rmlint/archive/${RMLINT_COMMIT}.tar.gz -> ${P}-${RMLINT_COMMIT}.tar.gz"
S="${WORKDIR}/${PN}-${RMLINT_COMMIT}"

# rmlint, bundled FTS, xxHash, MetroHash, BLAKE2/BLAKE3, and SHA-3/MurmurHash.
LICENSE="GPL-3+ BSD BSD-2 MIT CC0-1.0 public-domain"
SLOT="0"
KEYWORDS="~amd64"
# The upstream pytest suite needs additional Python and filesystem tooling.
RESTRICT="test"

DEPEND="
	>=dev-libs/elfutils-0.165:=
	>=dev-libs/glib-2.74:2
	dev-libs/json-glib
	sys-apps/util-linux:0=
"
RDEPEND="${DEPEND}"
BDEPEND="
	>=dev-python/sphinx-8
	sys-devel/gettext
	virtual/pkgconfig
"

DOCS=( README.rst CHANGELOG.md COPYING )

src_configure() {
	tc-export AR CC NM PKG_CONFIG RANLIB
}

src_compile() {
	escons --without-gui PREFIX="${EPREFIX}/usr" STRIP=0
}

src_install() {
	escons --without-gui PREFIX="${EPREFIX}/usr" STRIP=0 DESTDIR="${D}" install-cli
	einstalldocs

	# Preserve the notices required for redistributing the bundled code.
	local f
	for f in fts.c fts.h; do
		sed -n '/^\/\*[-]\?$/,/^ \*\//p; /^ \*\//q' "lib/fts/${f}" \
			> "${T}/${f}.license" || die
		dodoc "${T}/${f}.license"
	done
	sed -n '/^\/\/ The MIT License/,/^$/p' lib/checksums/metrohash128.c \
		> "${T}/metrohash.license" || die
	dodoc "${T}/metrohash.license"
	newdoc lib/checksums/xxhash/LICENSE xxhash.license
}
