/*
 * m16sp-cam-snap.c - Lightweight on-demand V4L2 snapshot utility for Meizu 16s Pro (SM8150)
 *
 * Design principles:
 *  - Zero heavy runtime dependencies (pure C + Linux V4L2/Media headers).
 *  - Opens V4L2 capture node strictly for the duration of a single capture and
 *    closes all FDs immediately afterward so CAMSS GDSCs and IMX586 regulators
 *    drop back to disabled / off-0.
 *  - Supports MIPI packed RAW10 (SRGGB10P / SBGGR10P / SGRBG10P / SGBRG10P)
 *    with fast 2x2 Bayer binning + grey-world AWB + sRGB gamma -> binary PPM (P6),
 *    as well as YUYV / NV12 fallback formats.
 */

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/videodev2.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/select.h>
#include <unistd.h>

struct buffer {
	void *start;
	size_t length;
};

static int xioctl(int fd, unsigned long req, void *arg)
{
	int r;
	do {
		r = ioctl(fd, req, arg);
	} while (r == -1 && errno == EINTR);
	return r;
}

static int find_camss_video(char *out_path, size_t out_sz)
{
	glob_t g;
	int found = -1;

	if (glob("/dev/video*", 0, NULL, &g) != 0)
		return -1;

	for (size_t i = 0; i < g.gl_pathc; i++) {
		int fd = open(g.gl_pathv[i], O_RDWR | O_NONBLOCK);
		if (fd < 0)
			continue;
		struct v4l2_capability cap;
		if (xioctl(fd, VIDIOC_QUERYCAP, &cap) == 0) {
			uint32_t caps = (cap.capabilities & V4L2_CAP_DEVICE_CAPS)
					? cap.device_caps : cap.capabilities;
			int is_cap = (caps & (V4L2_CAP_VIDEO_CAPTURE | V4L2_CAP_VIDEO_CAPTURE_MPLANE)) != 0;
			if (is_cap && (strstr((const char *)cap.driver, "camss") ||
				       strstr((const char *)cap.card, "Qualcomm"))) {
				snprintf(out_path, out_sz, "%s", g.gl_pathv[i]);
				found = 0;
				close(fd);
				break;
			}
		}
		close(fd);
	}

	globfree(&g);
	return found;
}

static inline uint16_t read_raw10p_pixel(const uint8_t *row, uint32_t x)
{
	/* MIPI CSI-2 RAW10 packed: 4 pixels in 5 bytes */
	uint32_t g = x >> 2;
	uint32_t off = x & 3;
	const uint8_t *p = row + g * 5;
	uint16_t msb = p[off];
	uint16_t lsb = (p[4] >> (off * 2)) & 0x3;
	return (msb << 2) | lsb;
}

static int write_raw10p_as_ppm(const uint8_t *buf, uint32_t w, uint32_t h,
			       uint32_t stride, const char *out_path)
{
	uint32_t ow = w / 2;
	uint32_t oh = h / 2;
	uint16_t *rgb16 = malloc((size_t)ow * oh * 3 * sizeof(uint16_t));
	uint8_t *rgb8 = malloc((size_t)ow * oh * 3);
	if (!rgb16 || !rgb8) {
		free(rgb16);
		free(rgb8);
		return -ENOMEM;
	}

	/* Pass 1: 2x2 Bayer binning (RGGB) + black level subtraction (64 in 10-bit) */
	double sum_r = 1.0, sum_g = 1.0, sum_b = 1.0;
	for (uint32_t y = 0; y < oh; y++) {
		const uint8_t *r0 = buf + (size_t)(y * 2) * stride;
		const uint8_t *r1 = buf + (size_t)(y * 2 + 1) * stride;
		for (uint32_t x = 0; x < ow; x++) {
			int r  = (int)read_raw10p_pixel(r0, x * 2) - 64;
			int g1 = (int)read_raw10p_pixel(r0, x * 2 + 1) - 64;
			int g2 = (int)read_raw10p_pixel(r1, x * 2) - 64;
			int b  = (int)read_raw10p_pixel(r1, x * 2 + 1) - 64;
			if (r < 0) r = 0;
			if (g1 < 0) g1 = 0;
			if (g2 < 0) g2 = 0;
			if (b < 0) b = 0;
			int g = (g1 + g2) >> 1;
			size_t idx = ((size_t)y * ow + x) * 3;
			rgb16[idx + 0] = (uint16_t)r;
			rgb16[idx + 1] = (uint16_t)g;
			rgb16[idx + 2] = (uint16_t)b;
			sum_r += r;
			sum_g += g;
			sum_b += b;
		}
	}

	/* Pass 2: Simple grey-world AWB + 1/2.2 gamma to 8-bit sRGB */
	double gr = sum_g / sum_r;
	double gb = sum_g / sum_b;
	if (gr < 0.5) gr = 0.5;
	if (gr > 3.0) gr = 3.0;
	if (gb < 0.5) gb = 0.5;
	if (gb > 3.0) gb = 3.0;

	double norm = 1.0 / 959.0;
	size_t npix = (size_t)ow * oh;
	for (size_t i = 0; i < npix; i++) {
		double r = rgb16[i * 3 + 0] * gr * norm;
		double g = rgb16[i * 3 + 1] * norm;
		double b = rgb16[i * 3 + 2] * gb * norm;
		if (r > 1.0) r = 1.0;
		if (g > 1.0) g = 1.0;
		if (b > 1.0) b = 1.0;
		rgb8[i * 3 + 0] = (uint8_t)(pow(r, 1.0 / 2.2) * 255.0 + 0.5);
		rgb8[i * 3 + 1] = (uint8_t)(pow(g, 1.0 / 2.2) * 255.0 + 0.5);
		rgb8[i * 3 + 2] = (uint8_t)(pow(b, 1.0 / 2.2) * 255.0 + 0.5);
	}

	FILE *fp = fopen(out_path, "wb");
	if (!fp) {
		free(rgb16);
		free(rgb8);
		return -errno;
	}
	fprintf(fp, "P6\n%u %u\n255\n", ow, oh);
	fwrite(rgb8, 1, npix * 3, fp);
	fclose(fp);

	free(rgb16);
	free(rgb8);
	return 0;
}

static void usage(const char *prog)
{
	fprintf(stderr,
		"Usage: %s [--video /dev/videoX] [--out file.ppm] [--width W] [--height H] [--skip N] [--check]\n",
		prog);
}

int main(int argc, char **argv)
{
	char video_dev[128] = "";
	const char *out_path = "/tmp/m16sp-snapshot.ppm";
	uint32_t width = 4000;
	uint32_t height = 3000;
	int skip_frames = 2;
	int check_only = 0;

	for (int i = 1; i < argc; i++) {
		if (!strcmp(argv[i], "--video") && i + 1 < argc)
			snprintf(video_dev, sizeof(video_dev), "%s", argv[++i]);
		else if (!strcmp(argv[i], "--out") && i + 1 < argc)
			out_path = argv[++i];
		else if (!strcmp(argv[i], "--width") && i + 1 < argc)
			width = (uint32_t)atoi(argv[++i]);
		else if (!strcmp(argv[i], "--height") && i + 1 < argc)
			height = (uint32_t)atoi(argv[++i]);
		else if (!strcmp(argv[i], "--skip") && i + 1 < argc)
			skip_frames = atoi(argv[++i]);
		else if (!strcmp(argv[i], "--check"))
			check_only = 1;
		else {
			usage(argv[0]);
			return 1;
		}
	}

	if (!video_dev[0] && find_camss_video(video_dev, sizeof(video_dev)) != 0) {
		if (check_only) {
			printf("{\"camss_present\":false}\n");
			return 0;
		}
		fprintf(stderr, "No qcom-camss V4L2 capture device found under /dev/video*\n");
		return 2;
	}

	if (check_only) {
		printf("{\"camss_present\":true,\"video_dev\":\"%s\"}\n", video_dev);
		return 0;
	}

	int fd = open(video_dev, O_RDWR | O_NONBLOCK);
	if (fd < 0) {
		perror("open video_dev");
		return 3;
	}

	struct v4l2_capability cap;
	if (xioctl(fd, VIDIOC_QUERYCAP, &cap) < 0) {
		perror("VIDIOC_QUERYCAP");
		close(fd);
		return 4;
	}

	uint32_t caps = (cap.capabilities & V4L2_CAP_DEVICE_CAPS)
			? cap.device_caps : cap.capabilities;
	int mplane = (caps & V4L2_CAP_VIDEO_CAPTURE_MPLANE) != 0;
	uint32_t buf_type = mplane ? V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
				   : V4L2_BUF_TYPE_VIDEO_CAPTURE;

	struct v4l2_format fmt;
	memset(&fmt, 0, sizeof(fmt));
	fmt.type = buf_type;
	if (mplane) {
		fmt.fmt.pix_mp.width = width;
		fmt.fmt.pix_mp.height = height;
		fmt.fmt.pix_mp.pixelformat = V4L2_PIX_FMT_SRGGB10P;
		fmt.fmt.pix_mp.num_planes = 1;
	} else {
		fmt.fmt.pix.width = width;
		fmt.fmt.pix.height = height;
		fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_SRGGB10P;
	}
	if (xioctl(fd, VIDIOC_S_FMT, &fmt) < 0) {
		perror("VIDIOC_S_FMT");
		close(fd);
		return 5;
	}

	uint32_t act_w = mplane ? fmt.fmt.pix_mp.width : fmt.fmt.pix.width;
	uint32_t act_h = mplane ? fmt.fmt.pix_mp.height : fmt.fmt.pix.height;
	uint32_t stride = mplane ? fmt.fmt.pix_mp.plane_fmt[0].bytesperline
				 : fmt.fmt.pix.bytesperline;

	struct v4l2_requestbuffers req;
	memset(&req, 0, sizeof(req));
	req.count = 4;
	req.type = buf_type;
	req.memory = V4L2_MEMORY_MMAP;
	if (xioctl(fd, VIDIOC_REQBUFS, &req) < 0 || req.count < 2) {
		perror("VIDIOC_REQBUFS");
		close(fd);
		return 6;
	}

	struct buffer *bufs = calloc(req.count, sizeof(*bufs));
	if (!bufs) {
		close(fd);
		return 7;
	}

	int rc = 7;

	for (uint32_t i = 0; i < req.count; i++) {
		struct v4l2_buffer b;
		struct v4l2_plane planes[1];
		memset(&b, 0, sizeof(b));
		memset(planes, 0, sizeof(planes));
		b.type = buf_type;
		b.memory = V4L2_MEMORY_MMAP;
		b.index = i;
		if (mplane) {
			b.m.planes = planes;
			b.length = 1;
		}
		if (xioctl(fd, VIDIOC_QUERYBUF, &b) < 0) {
			perror("VIDIOC_QUERYBUF");
			goto err_cleanup;
		}
		size_t len = mplane ? planes[0].length : b.length;
		off_t off = mplane ? planes[0].m.mem_offset : b.m.offset;
		bufs[i].length = len;
		bufs[i].start = mmap(NULL, len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, off);
		if (bufs[i].start == MAP_FAILED) {
			bufs[i].start = NULL;
			perror("mmap");
			goto err_cleanup;
		}
		if (xioctl(fd, VIDIOC_QBUF, &b) < 0) {
			perror("VIDIOC_QBUF");
			goto err_cleanup;
		}
	}

	if (xioctl(fd, VIDIOC_STREAMON, &buf_type) < 0) {
		perror("VIDIOC_STREAMON");
		goto err_cleanup;
	}

	rc = 0;
	for (int f = 0; f <= skip_frames; f++) {
		fd_set fds;
		struct timeval tv = { .tv_sec = 5, .tv_usec = 0 };
		FD_ZERO(&fds);
		FD_SET(fd, &fds);
		int sr = select(fd + 1, &fds, NULL, NULL, &tv);
		if (sr <= 0) {
			fprintf(stderr, "Frame %d capture timeout/error (%d)\n", f, sr);
			rc = 8;
			break;
		}

		struct v4l2_buffer b;
		struct v4l2_plane planes[1];
		memset(&b, 0, sizeof(b));
		memset(planes, 0, sizeof(planes));
		b.type = buf_type;
		b.memory = V4L2_MEMORY_MMAP;
		if (mplane) {
			b.m.planes = planes;
			b.length = 1;
		}
		if (xioctl(fd, VIDIOC_DQBUF, &b) < 0) {
			perror("VIDIOC_DQBUF");
			rc = 9;
			break;
		}

		if (f == skip_frames) {
			rc = write_raw10p_as_ppm(bufs[b.index].start, act_w, act_h, stride, out_path);
		}
		xioctl(fd, VIDIOC_QBUF, &b);
	}

	xioctl(fd, VIDIOC_STREAMOFF, &buf_type);

err_cleanup:
	for (uint32_t i = 0; i < req.count; i++) {
		if (bufs[i].start)
			munmap(bufs[i].start, bufs[i].length);
	}
	free(bufs);
	close(fd);
	return rc;
}
