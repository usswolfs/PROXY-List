package com.example.subliminalfrequencygenerator.data

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlin.math.sin

class BinauralBeatGenerator {

    private var audioTrack: AudioTrack? = null
    private val sampleRate = 44100
    private val coroutineScope = CoroutineScope(Dispatchers.Default)

    private var isPlaying = false
    private var leftFrequency = 440.0 // A4 note
    private var rightFrequency = 444.0 // ~A4 + 4Hz

    fun setFrequencies(left: Double, right: Double) {
        leftFrequency = left
        rightFrequency = right
    }

    fun play() {
        if (isPlaying) return

        val bufferSize = AudioTrack.getMinBufferSize(
            sampleRate,
            AudioFormat.CHANNEL_OUT_STEREO,
            AudioFormat.ENCODING_PCM_16BIT
        )

        audioTrack = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                    .build()
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(sampleRate)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO)
                    .build()
            )
            .setBufferSizeInBytes(bufferSize)
            .build()

        audioTrack?.play()
        isPlaying = true

        coroutineScope.launch {
            val buffer = ShortArray(bufferSize)
            var angleLeft = 0.0
            var angleRight = 0.0

            while (isActive && isPlaying) {
                for (i in 0 until bufferSize step 2) {
                    val sampleLeft = (sin(angleLeft) * Short.MAX_VALUE).toInt().toShort()
                    val sampleRight = (sin(angleRight) * Short.MAX_VALUE).toInt().toShort()

                    buffer[i] = sampleLeft
                    buffer[i + 1] = sampleRight

                    angleLeft += 2 * Math.PI * leftFrequency / sampleRate
                    angleRight += 2 * Math.PI * rightFrequency / sampleRate
                }
                audioTrack?.write(buffer, 0, bufferSize)
            }
        }
    }

    fun stop() {
        if (!isPlaying) return
        isPlaying = false
        audioTrack?.stop()
        audioTrack?.release()
        audioTrack = null
    }
}
